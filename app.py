"""Launch a private, loopback-only zPYQ window. No external web services."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import secrets
import subprocess
import sys
import time
import webbrowser

from organizer.run import Workspace

UI = Path(__file__).resolve().parent/'ui'
FILES = {'/':('index.html','text/html'),'/style.css':('style.css','text/css'),
         '/app.js':('app.js','application/javascript')}


def choose():
    import tkinter
    from tkinter import filedialog
    window = tkinter.Tk()
    window.withdraw()
    window.attributes('-topmost',True)
    try:
        value = filedialog.askdirectory(parent=window,title='Choose folder for zPYQ')
        sys.stdout.buffer.write(value.encode('utf-8'))
    finally:
        window.destroy()


def open_local(path, folder):
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or (folder and not path.is_dir()) or (
        not folder and (path.suffix.lower()!='.pdf' or not path.is_file())):
        raise ValueError('File or folder is unavailable.')
    if os.name=='nt':
        os.startfile(str(path))
    else:
        subprocess.Popen(['open' if sys.platform=='darwin' else 'xdg-open',str(path)])


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,data,kind='application/json',status=200):
        if kind=='application/json':
            data = json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get('Host')!=self.server.host or self.path not in FILES:
            return self.send({},status=404)
        file,kind = FILES[self.path]
        self.send((UI/file).read_bytes(),kind)

    def do_POST(self):
        if (self.headers.get('Host')!=self.server.host or self.headers.get('Origin')!='http://'+self.server.host
            or not secrets.compare_digest(self.server.token,self.headers.get('X-zPYQ',''))):
            return self.send({},status=403)
        self.server.last_seen = time.monotonic()
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0<size<=128*1024:
                raise ValueError('Request too large.')
            result = self.action(self.path,json.loads(self.rfile.read(size)))
        except (ValueError,TypeError,KeyError,OSError,AttributeError,subprocess.SubprocessError) as exc:
            return self.send({'error':str(exc)},status=400)
        self.send(result)

    def action(self,route,args):
        work = self.server.work
        if route=='/state':
            return work.snapshot()
        if route=='/pick':
            cmd = [sys.executable]
            if not getattr(sys,'frozen',False):
                cmd.append(str(Path(__file__).resolve()))
            result = subprocess.run(cmd+['--pick'],capture_output=True,
                                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if result.returncode:
                raise ValueError('The folder picker could not open. Paste a folder path instead.')
            path = result.stdout.decode('utf-8').rstrip('\r\n')
            return {'path':path}
        if route=='/start':
            work.start(args)
            return work.snapshot()
        if route=='/stop':
            work.cancel.set()
            return {}
        if route=='/rows':
            with work.lock:
                return [{k:v for k,v in row.items() if k not in ('digest','problem')}
                        for row in work.previous.get('rows',[])]
        if route=='/resolve':
            return dict(path=work.resolve(args))
        if route=='/open':
            with work.lock:
                if args.get('kind')=='folder':
                    open_local(work.previous['output'],True)
                else:
                    row = work.row(args['index'])
                    open_local(row['path'] if args.get('kind')=='source' else row['output'],False)
            return {}
        raise ValueError('Unknown action.')


def create_server(home):
    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.host = '127.0.0.1:'+str(server.server_port)
    server.token = secrets.token_urlsafe(32)
    server.work = Workspace(home)
    server.last_seen = time.monotonic()
    server.timeout = 1
    return server


def open_window(url):
    if os.name=='nt':
        for location in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
            if location not in os.environ:
                continue
            for name in ('Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe'):
                exe = Path(os.environ[location])/name
                if exe.is_file():
                    try:
                        subprocess.Popen([str(exe),'--app='+url,'--window-size=1200,820'])
                        return
                    except OSError:
                        pass
    webbrowser.open(url,new=1)


def main():
    if sys.argv[1:]==['--pick']:
        return choose()
    home = Path(os.environ.get('LOCALAPPDATA',Path.home()/'.local'/'share'))/'zPYQ'
    with create_server(home) as server:
        url = 'http://'+server.host+'/#'+server.token
        print('zPYQ is running on this computer. Keep this window open.\nIf the app did not open, paste this private address in your browser:\n'+url,flush=True)
        open_window(url)
        while True:
            server.handle_request()
            if server.work.state['running']:
                server.last_seen = time.monotonic()
            if time.monotonic()-server.last_seen>180:
                return


if __name__=='__main__':
    main()
