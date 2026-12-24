"""Controle local do painel. Somente a função control roda com privilégio."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile

UNIT = 'monitor-rf-hdmi.service'
CONFIG = Path('/etc/monitor-rf-hdmi/output')
DRM = Path('/sys/class/drm')
RES = r'[1-9][0-9]{2,4}x[1-9][0-9]{2,4}'
PORT = r'HDMI-A-[1-9][0-9]?'


def connector(port, mode):
    if not re.fullmatch(PORT,port) or not re.fullmatch(RES+'|auto',mode):
        raise ValueError('Seleção HDMI inválida.')
    found = []
    for path in DRM.glob('card[0-9]*-'+port):
        if (path/'status').read_text().strip() == 'connected':
            found.append(path)
    if len(found)!=1:
        raise ValueError('Monitor ausente ou conector ambíguo. Atualize a lista.')
    if mode!='auto' and mode not in (found[0]/'modes').read_text().splitlines():
        raise ValueError('Resolução não anunciada pelo monitor.')
    return found[0]


def system(*args):
    subprocess.run(['/usr/bin/systemctl',*args,UNIT],check=True,timeout=6,
                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)


def save_output(value):
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent,mode='w',delete=False) as new:
        new.write(value)
    path = Path(new.name)
    try:
        path.chmod(0o644)
        path.replace(CONFIG)
    finally:
        path.unlink(missing_ok=True)


def desktop_running():
    if Path('/etc/systemd/system/display-manager.service').exists():
        return True
    return subprocess.run(['/usr/bin/systemctl','is-active','--quiet','display-manager.service'],
                          stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,timeout=3).returncode == 0


def apply(req):
    if (not isinstance(req,dict) or set(req)!={'enabled','port','mode'} or
        type(req['enabled']) is not bool or not all(isinstance(req[k],str) for k in ('port','mode'))):
        raise ValueError('Configuração inválida.')
    if not req['enabled']:
        if req['port'] or req['mode']:
            raise ValueError('Desativação inválida.')
        system('--no-block','disable','--now')
        return
    if desktop_running():
        raise ValueError('Use o modo exclusivo apenas no sistema Lite sem ambiente gráfico.')
    port, mode = req['port'], req['mode']
    connector(port,mode)
    old = CONFIG.read_text() if CONFIG.exists() else None
    save_output(f'{port} {mode}\n')
    try:
        system('enable')
        system('--no-block','restart')
    except (OSError,subprocess.SubprocessError):
        if old is None:
            CONFIG.unlink(missing_ok=True)
        else:
            save_output(old)
        raise


def control():
    # Um pedido de tamanho limitado por conexão local. O socket só aceita o grupo do serviço.
    try:
        raw = sys.stdin.buffer.readline(512)
        if not raw.endswith(b'\n'):
            raise ValueError('Pedido incompleto.')
        request = json.loads(raw)
        if request == {'action':'check'}:
            state = subprocess.check_output(['/usr/bin/systemctl','show','-p','LoadState','--value',UNIT],
                                            stdin=subprocess.DEVNULL,timeout=4,text=True)
            result = {'ready':state.strip()=='loaded'}
        else:
            apply(request)
            result = {'ok':True}
    except (UnicodeError,json.JSONDecodeError):
        result = {'error':'Pedido inválido.'}
    except ValueError as exc:
        result = {'error':str(exc)}
    except (OSError,subprocess.SubprocessError):
        result = {'error':'Falha ao configurar a saída HDMI. Confira o serviço e o monitor.'}
    print(json.dumps(result),flush=True)


def check_installation():
    """Verifica o serviço com o mesmo acesso do painel, mesmo sem uma tela ligada."""
    if os.geteuid()==0:
        sys.exit('O teste HDMI exige o usuário do painel.')
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(10)
            client.connect('/run/sentinela-hdmi.sock')
            client.sendall(b'{"action":"check"}\n')
            with client.makefile('rb') as stream:
                if json.loads(stream.readline(512)) == {'ready':True}:
                    return
    except (ValueError,OSError):
        pass
    sys.exit('O painel não conseguiu validar o controle HDMI durante a instalação.')


def xrandr_args(query, port, mode, drm_id):
    # O nome no Xorg costuma ser HDMI-1. Prefira o ID do conector DRM se disponível.
    outputs = {}
    current = None
    for line in query.splitlines():
        match = re.match(r'^(HDMI-(?:A-)?[0-9]+) (connected|disconnected)\b',line)
        if match:
            current = match[1] if match[2]=='connected' else None
            if current:
                outputs[current] = None
        elif line and not line[0].isspace():
            current = None
        elif current and (ident:=re.fullmatch(r'\s*CONNECTOR_ID:\s*(\d+)\s*',line)):
            outputs[current] = ident[1]
    if drm_id and any(outputs.values()):
        matches = [k for k,v in outputs.items() if v==drm_id]
    else:
        matches = [k for k in outputs if k in (port,port.replace('HDMI-A-','HDMI-'))]
    if len(matches)!=1:
        raise ValueError('O Xorg não encontrou a saída escolhida.')
    output = matches[0]
    args = ['/usr/bin/xrandr','--output',output,'--primary','--pos','0x0']
    args.extend(['--preferred'] if mode=='auto' else ['--mode',mode])
    for name in outputs:
        if name!=output:
            args.extend(['--output',name,'--off'])
    return args


def view():
    if os.geteuid()==0:
        raise RuntimeError('O visualizador requer usuário sem privilégios.')
    if CONFIG.exists():
        port,mode = CONFIG.read_text().split()
        folder = connector(port,mode)
        ident = folder/'connector_id'
        query = subprocess.check_output(['/usr/bin/xrandr','--prop'],text=True,timeout=8)
        args = xrandr_args(query,port,mode,ident.read_text().strip() if ident.exists() else None)
        subprocess.run(args,timeout=10,check=True)
        print('HDMI aplicado',port,mode,flush=True)
    os.execl('/usr/bin/python3','python3','-I','/usr/local/lib/monitor-rf/screen.py')


if __name__=='__main__':
    if sys.argv[1:]==['control']:
        control()
    elif sys.argv[1:]==['check']:
        check_installation()
    elif sys.argv[1:]==['view']:
        view()
    else:
        sys.exit(2)
