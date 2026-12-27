"""Build a fresh Windows x64 directory and verify its portable archive."""
import hashlib
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from datetime import datetime
from zipfile import ZipFile, ZIP_DEFLATED

from engine import VERSION
from workspace import checksum

BASE=Path(__file__).resolve().parent


def create(out):
    if sys.platform!='win32' or platform.machine().lower() not in ('amd64','x86_64') or sys.maxsize<2**32:
        raise RuntimeError('Windows x64 required')
    out.mkdir(parents=True,exist_ok=False)
    packaging=out/'work'
    packaging.mkdir()
    command=[sys.executable,'-m','PyInstaller','--onedir','--windowed','--name','FrameLog',
             '--specpath',str(packaging),'--workpath',str(packaging/'analysis'),
             '--distpath',str(out),'--icon',str(BASE/'FrameLog.ico'),
             '--add-data',str(BASE/'style.qss')+';.',
             '--exclude-module','PySide2','--exclude-module','PyQt5',
             '--exclude-module','reports',str(BASE/'framelog.py')]
    subprocess.run(command,cwd=BASE,check=True)
    target=out/'FrameLog'
    if not (target/'FrameLog.exe').is_file():raise FileNotFoundError('FrameLog.exe')
    for doc in ('QUICKSTART.md','CHANGELOG.md','requirements.txt'):
        shutil.copyfile(BASE/doc,target/doc)
    if (BASE/'guide').is_dir():shutil.copytree(BASE/'guide',target/'guide')
    archive=out/f'FrameLog-{VERSION}-Windows-x64.zip'
    with ZipFile(archive,'x',compression=ZIP_DEFLATED,compresslevel=6) as z:
        for file in sorted(target.rglob('*')):
            if file.is_file():z.write(file,file.relative_to(out))
    sha=checksum(archive)
    with ZipFile(archive) as z:
        for name in z.namelist():
            if hashlib.sha256(z.read(name)).hexdigest()!=checksum(out/name):
                raise OSError('Mismatch in '+name)
    if checksum(archive)!=sha:raise IOError('Archive changed')
    archive.with_suffix('.sha256').write_text(sha+'  '+archive.name+'\n',encoding='ascii')
    print('Verified',archive,sha)


if __name__=='__main__':
    create(Path(sys.argv[1]).resolve() if len(sys.argv)>1 else
           BASE/'dist'/(VERSION+'-'+datetime.now().strftime('%Y%m%d-%H%M%S')))