"""Prepara fontes modulares para o contrato de oito arquivos do atualizador v0.3.1."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
# Apenas módulos internos com nomes distintos e dependências da biblioteca padrão.
# O resultado é código Python comum, conferido pelo mesmo instalador de antes.
MODULES = {'monitor.py': [('from restore import start_managed', 'restore.py')],
           'radio.py': [('from rds import RDSDecoder', 'rds.py'),
                        ('from rds2 import BroadcastDecoder', 'rds2.py'),
                        ('from acquisition import Acquisition', 'acquisition.py'),
                        ('from modulation import DEFAULT_MOD, ModulationMeter, ModulationPath, mod_settings, modulation, usable_mpx', 'modulation.py')]}


def bundle(destination):
    # Manter o contrato de oito arquivos do atualizador instalado.
    pages = (ROOT/'painel.html').read_bytes()+b'<!-- FM-MODULATION -->'+(ROOT/'modulacao.html').read_bytes()
    if len(pages)>1024*1024:
        raise ValueError('Páginas acima do limite do atualizador')
    (destination/'painel.html').write_bytes(pages)
    (destination/'painel.html').chmod(0o644)
    for target, imports in MODULES.items():
        source = (ROOT/target).read_text()
        for marker, filename in imports:
            if source.splitlines().count(marker) != 1:
                raise ValueError('Importação não encontrada ou duplicada: '+marker)
            source = '\n'.join((ROOT/filename).read_text() if line == marker else line
                               for line in source.split('\n'))
        compile(source, target, 'exec')
        if len(source.encode()) > 1024 * 1024:
            raise ValueError('Arquivo excede o limite do atualizador')
        (destination/target).write_text(source)
        (destination/target).chmod(0o644)


if __name__ == '__main__':
    bundle(Path(sys.argv[1]))
