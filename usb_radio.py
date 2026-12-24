"""Um processo de captura por emissora. Confirme a porta antes da sintonia."""
import ctypes
import hashlib
import os
from pathlib import Path
import re
import sys

USB_SYS = Path('/sys/bus/usb/devices')
RTL_IDS = {('0bda', '2832'), ('0bda', '2838')}


def valid_port(value):
    return isinstance(value, str) and bool(re.fullmatch(
        r'[0-9a-f]{12}:[1-9][0-9]{0,2}(?:\.[1-9][0-9]{0,2}){0,6}', value))


def inventory():
    # O número do barramento pode mudar no boot. A identidade usa o caminho
    # físico do controlador e a sequência de portas até o receptor.
    found = {}
    for usb in USB_SYS.glob('[0-9]*-[0-9]*'):
        if not re.fullmatch(r'[0-9]+-[0-9.]+', usb.name):
            continue
        try:
            device = usb.resolve(strict=True)
            def read(key):
                return (device / key).read_text().strip()
            if (read('idVendor'), read('idProduct')) not in RTL_IDS:
                continue
            root = next(d for d in device.parents if re.fullmatch(r'usb[0-9]+', d.name))
            controller = str(root.parent)
            # No RP1 o identificador da instância xHCI pode ser alocado no boot.
            if re.fullmatch(r'xhci-hcd\.[0-9]+(?:\.auto)?', root.parent.name) and root.parent.parent.name.endswith('.usb'):
                controller = str(root.parent.parent)
            tag = hashlib.sha256(controller.encode()).hexdigest()[:12]
            port = tag + ':' + read('devpath')
            if not valid_port(port):
                continue
            node = '/dev/bus/usb/%03d/%03d' % (int(read('busnum')), int(read('devnum')))
            if port in found:
                raise RuntimeError('Identificação ambígua de controlador USB')
            found[port] = dict(port=port, path=usb.name, node=node)
        except (OSError, ValueError, StopIteration):
            continue
    return found


class _Descriptor(ctypes.Structure):
    # libusb_device_descriptor, em ordem nativa.
    _fields_ = [('header', ctypes.c_ubyte * 8),
                ('vendor', ctypes.c_uint16), ('product', ctypes.c_uint16),
                ('tail', ctypes.c_ubyte * 6)]


def usb_order():
    """Ordem do libusb usado por rtl_sdr. Não ordenar por devnum ou pelo lsusb."""
    lib = ctypes.CDLL('libusb-1.0.so.0')
    ptr = ctypes.c_void_p
    ctx = ptr()
    devices = ctypes.POINTER(ptr)()
    lib.libusb_get_device_list.restype = ctypes.c_ssize_t
    lib.libusb_get_bus_number.restype = ctypes.c_uint8
    lib.libusb_get_device_address.restype = ctypes.c_uint8
    lib.libusb_free_device_list.restype = None
    lib.libusb_exit.restype = None
    if lib.libusb_init(ctypes.byref(ctx)) != 0:
        raise OSError('libusb indisponível')
    try:
        count = lib.libusb_get_device_list(ctx, ctypes.byref(devices))
        if count < 0:
            raise OSError('Falha na enumeração USB')
        try:
            order = []
            for i in range(count):
                dev = ptr(devices[i])
                desc = _Descriptor()
                if lib.libusb_get_device_descriptor(dev, ctypes.byref(desc)) != 0:
                    raise OSError('Descritor USB indisponível')
                if desc.vendor == 0x0bda and desc.product in (0x2832, 0x2838):
                    bus = lib.libusb_get_bus_number(dev)
                    address = lib.libusb_get_device_address(dev)
                    order.append(f'/dev/bus/usb/{bus:03d}/{address:03d}')
            return order
        finally:
            lib.libusb_free_device_list(devices, 1)
    finally:
        lib.libusb_exit(ctx)


def target(port):
    device = inventory().get(port)
    if not device:
        raise OSError('Porta sem receptor')
    node = device['node']
    order = usb_order()
    if order.count(node) != 1:
        raise OSError('Não foi possível resolver o endereço USB')
    return order.index(node), node


def opened_nodes():
    nodes = set()
    for fd in Path('/proc/self/fd').iterdir():
        try:
            path = os.readlink(fd)
        except FileNotFoundError:
            continue
        if path.startswith('/dev/bus/usb/'):
            nodes.add(path)
    return nodes


def verify(port, node):
    if opened_nodes() != {node} or inventory().get(port, {}).get('node') != node:
        raise OSError('USB mudou durante a abertura. Sintonia recusada.')


def capture(port, frequency, rate, gain, ppm):
    # O índice é descartável. Nunca usar a busca por prefixo de serial de
    # rtl_sdr -d, que pode escolher outro receptor se só sobrou um dongle.
    index, node = target(port)
    lib = ctypes.CDLL('librtlsdr.so.0')
    ptr = ctypes.c_void_p
    dev = ptr()
    cb_type = ctypes.CFUNCTYPE(None, ptr, ctypes.c_uint32, ptr)
    lib.rtlsdr_open.argtypes = [ctypes.POINTER(ptr), ctypes.c_uint32]
    lib.rtlsdr_read_async.argtypes = [ptr, cb_type, ptr, ctypes.c_uint32, ctypes.c_uint32]
    if lib.rtlsdr_open(ctypes.byref(dev), index) != 0 or not dev.value:
        raise OSError('Receptor indisponível ou ocupado')

    def apply(name, *args):
        if getattr(lib, 'rtlsdr_'+name)(dev, *args) != 0:
            raise OSError('Falha em '+name)

    @cb_type
    def send(buf, size, _):
        try:
            chunk = memoryview(ctypes.string_at(buf, size))
            while chunk:
                chunk = chunk[os.write(1, chunk):]
        except OSError:
            lib.rtlsdr_cancel_async(dev)

    try:
        verify(port, node)
        apply('set_sample_rate', rate)
        if ppm:
            apply('set_freq_correction', ppm)
        apply('set_center_freq', frequency)
        apply('set_tuner_gain_mode', int(gain != 0))
        if gain:
            apply('set_tuner_gain', round(gain*10))
        apply('reset_buffer')
        verify(port, node)
        print(f'USB {port} confirmada · {node} · {(frequency+rate//4)/1e6:g} MHz', file=sys.stderr)
        apply('read_async', send, None, 12, 65536)
    finally:
        lib.rtlsdr_close(dev)


if __name__ == '__main__':
    try:
        key, hz, sample_rate, db, correction = sys.argv[1:]
        capture(key, int(hz), int(sample_rate), float(db), int(correction))
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'Captura USB: {exc}', file=sys.stderr)
        sys.exit(1)
