"""Local, read-only, synthetic queue monitor. Never dispatches work."""
import argparse, datetime, http.server, json, pathlib, subprocess, sys
HERE=pathlib.Path(__file__).resolve().parent
ASSETS={"/":("index.html","text/html; charset=utf-8"),
        "/app.js":("app.js","text/javascript; charset=utf-8"),
        "/style.css":("style.css","text/css; charset=utf-8")}
def read_status(workspace):
    call=subprocess.run([sys.executable,"-B","-S",str(HERE/"daily_queue.py"),
                         "--workspace",str(workspace),"status"],
                        capture_output=True,timeout=14)
    if call.returncode:
        raise ValueError("合成队列读取失败；请在命令行检查工作区或任务契约。")
    result=json.loads(call.stdout)
    if result.get("synthetic") is not True or result.get("provider")!="MockProvider only":
        raise ValueError("拒绝非合成队列")
    return {"read_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),"status":result}
class LocalServer(http.server.ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self,port,workspace):
        self.workspace=workspace
        super().__init__(("127.0.0.1",port),Handler)
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def payload(self,code,data,typ):
        self.send_response(code)
        self.send_header("Content-Type",typ)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Content-Length",str(len(data))); self.end_headers()
        try: self.wfile.write(data)
        except BrokenPipeError: pass
    def error_json(self,code,msg):
        self.payload(code,json.dumps({"error":msg},ensure_ascii=False).encode(),"application/json; charset=utf-8")
    def do_GET(self):
        if self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}":
            return self.error_json(400,"只接受本机回环地址")
        if self.path in ASSETS:
            name,typ=ASSETS[self.path]
            return self.payload(200,(HERE/name).read_bytes(),typ)
        if self.path=="/api/status":
            try: result=read_status(self.server.workspace)
            except (ValueError,OSError,subprocess.TimeoutExpired):
                return self.error_json(503,"暂时无法核验队列，请检查 CLI；不显示旧数据。")
            return self.payload(200,json.dumps(result,ensure_ascii=False).encode(),"application/json; charset=utf-8")
        return self.error_json(404,"不存在的只读资源")
    def do_POST(self): self.error_json(405,"禁止网页写操作，使用明确 CLI 指令")
    do_PUT=do_DELETE=do_PATCH=do_POST
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--workspace",required=True); p.add_argument("--port",type=int,default=8765)
    args=p.parse_args()
    try:
        read_status(args.workspace) # Reject unknown/non-synthetic ledger before listening.
        with LocalServer(args.port,args.workspace) as server:
            print(f"http://127.0.0.1:{server.server_port}/",flush=True)
            server.serve_forever()
    except KeyboardInterrupt: pass
    except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
        print(str(exc),file=sys.stderr); sys.exit(2)
if __name__=="__main__": main()
