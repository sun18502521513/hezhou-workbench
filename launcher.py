"""Launch the local candidate and stop only our child. No model call on startup."""
import argparse,fcntl,http.client,json,os,pathlib,re,selectors,signal,socket,subprocess,sys,time
HERE=pathlib.Path(__file__).resolve().parent
CLI=pathlib.Path('/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex')
def choose(mode):
    # Reopening the launcher resumes the same local default session, not a new model call.
    return 'default'
def preflight(port,session,workbench):
    if not 1024<=port<=65535 or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',session):raise ValueError('端口或会话标签不合法')
    names=('server.py','index.html','app.js','style.css','core/agent.py','core/v0.6/real_intake.py') if workbench=='fixed' else ('public_input_server.py','report_delivery.py','session_registry.py','receipt_view.py','public_input.html','public_input.js','public_input.css','server.py','core/agent.py','core/v0.6/public_doc.py','core/v0.6/real_intake.py')
    for name in names:
        if not (HERE/name).is_file():raise ValueError('缺少运行文件：'+name)
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try:sock.bind(('127.0.0.1',port))
        except OSError:
            alternate=port+1 if port<65535 else port-1
            launcher='核舟公开文档.command' if workbench=='docs' else '核舟启动.command'
            raise ValueError(f'端口 {port} 已被占用。若本目录的同一会话已打开，请返回原页面，或结束原启动终端后重开。若其他程序或另一版本占用端口，可在当前目录尝试：bash {launcher} --port {alternate} （示例端口仍可能被占用，请另选空闲端口）。没有打开或关闭其他程序。')
    if not CLI.is_file() or not os.access(CLI,os.X_OK):
        print('提示：未发现官方 Codex CLI，已完成任务可查看；新模型任务请先安装并登录 ChatGPT。',flush=True)
    else:print('官方 Codex CLI 文件检查通过。新任务执行仍需已登录，启动不调用模型。',flush=True)
def wait_ready(child,url):
    deadline=time.monotonic()+12
    with selectors.DefaultSelector() as sel:
        sel.register(child.stdout,selectors.EVENT_READ)
        line=b''
        while time.monotonic()<deadline:
            if child.poll() is not None:raise ValueError('本地服务没有启动（会话可能已在另一个窗口运行）。')
            if sel.select(.15):
                b=os.read(child.stdout.fileno(),4096)
                if not b:raise ValueError('本地服务没有启动（会话可能已在另一个窗口运行）。')
                line+=b
                if b'\n' in line:
                    if line.splitlines()[0].decode()!=url:raise ValueError('本地服务启动回执不匹配。')
                    return
    raise ValueError('本地服务启动回执超时。')
def status(port):
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=12)
    try:
        c.request('GET','/api/status');r=c.getresponse()
        if r.status!=200:raise ValueError('本地状态读取失败。')
        d=json.loads(r.read(262144))
        if not isinstance(d,dict) or not {'state','revision','task_id','token'}<=d.keys():raise ValueError('本地状态不匹配。')
        return d
    finally:c.close()
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=['resume','new'],default='resume')
    p.add_argument('--workbench',choices=['fixed','docs'],default='fixed');p.add_argument('--port',type=int);p.add_argument('--session');p.add_argument('--no-open',action='store_true',help='QA: do not open any browser')
    a=p.parse_args();a.port=a.port if a.port is not None else (8768 if a.workbench=='docs' else 8767);session=a.session or ('public-doc' if a.workbench=='docs' else choose(a.mode));child=None
    def stop_signal(*_):raise KeyboardInterrupt()
    for sig in (signal.SIGTERM,signal.SIGHUP,signal.SIGINT):signal.signal(sig,stop_signal)
    try:
        preflight(a.port,session,a.workbench);url=f'http://127.0.0.1:{a.port}/'
        argv=[sys.executable,'-B','-S',str(HERE/('public_input_server.py' if a.workbench=='docs' else 'server.py')),str(a.port),session]
        if a.workbench=='docs' and a.session is None:argv.append('--managed')
        child=subprocess.Popen(argv,cwd=HERE,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
        wait_ready(child,url);d=status(a.port)
        print('READY '+json.dumps({'url':url,'session':d.get('session_id',session),'phase':d['state'].get('phase') if d.get('state') else 'empty','model_auto_dispatched':False},ensure_ascii=False),flush=True)
        print('核舟已运行。不要在执行中退出。按 Control-C 或关闭此终端结束本地服务。',flush=True)
        print('进化复盘：本目录 evolution.html',flush=True)
        if not a.no_open:
            result=subprocess.run(['/usr/bin/open',url],capture_output=True,timeout=10)
            if result.returncode:print('浏览器未能自动打开，请在浏览器访问 '+url,flush=True)
        while child.poll() is None:time.sleep(.2)
        raise ValueError('本地服务已退出。')
    except KeyboardInterrupt:print('\n正在停止本次核舟服务；不会自动重试未完成任务。',flush=True);return 0
    except (ValueError,OSError,subprocess.TimeoutExpired) as e:print('启动失败：'+str(e),file=sys.stderr,flush=True);return 1
    finally:
        if child is not None:
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
            for stream in (child.stdout,child.stderr):
                if stream:stream.close()
if __name__=='__main__':sys.exit(main())
