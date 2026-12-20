"""Local single-user AccessIQ web application. Starts on localhost only."""
import argparse
import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from src.workbench import state, acquire_uploaded, run_search, retrieval_candidates, extract, list_runs, list_reviews, grade_run, pages_for, compare_sources, source_pdf, ROOT

WEB=Path(__file__).resolve().parent/"web"
MAX_POST=30_000_000

class Handler(BaseHTTPRequestHandler):
    def respond(self,data,status=200):
        encoded=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)
    def do_GET(self):
        path=urlsplit(self.path)
        try:
            if path.path=="/api/state":return self.respond(state())
            if path.path=="/api/runs":return self.respond(list_runs())
            if path.path=="/api/reviews":return self.respond(list_reviews())
            if path.path=="/api/pages":
                return self.respond(pages_for(parse_qs(path.query).get("appraisal",[""])[0]))
            if path.path=="/api/source":
                args=parse_qs(path.query)
                aid=args.get("appraisal",[""])[0]
                payload=source_pdf(aid,args.get("sha256",[None])[0])
                self.send_response(200)
                self.send_header("Content-Type","application/pdf")
                self.send_header("Content-Disposition",f'inline; filename="{aid}.pdf"')
                self.send_header("Cache-Control","no-store")
                self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Content-Length",str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            if path.path=="/api/template":
                target=ROOT/"data/human_reference/extraction_template.csv"
            else:
                target=WEB/("index.html" if path.path=="/" else path.path.lstrip("/"))
                if target.resolve().parent!=WEB.resolve() or not target.is_file():
                    self.send_error(404);return
            content=target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type",mimetypes.guess_type(target)[0] or "application/octet-stream")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Length",str(len(content)))
            if path.path=="/api/template": self.send_header("Content-Disposition","attachment; filename=AccessIQ_human_reference_template.csv")
            self.end_headers()
            self.wfile.write(content)
        except Exception as error:self.respond({"error":str(error)},400)
    def do_POST(self):
        path=urlsplit(self.path)
        try:
            origin=self.headers.get("Origin")
            if origin and urlsplit(origin).netloc!=self.headers.get("Host"):
                self.respond({"error":"Only local same-origin requests are allowed."},403);return
            size=int(self.headers.get("Content-Length","0"))
            if size<0 or size>MAX_POST:raise ValueError("Upload exceeds limit")
            payload=self.rfile.read(size)
            if path.path=="/api/upload":
                aid=parse_qs(path.query).get("appraisal",[""])[0]
                return self.respond(acquire_uploaded(aid,payload))
            data=json.loads(payload or b"{}")
            if path.path=="/api/search":return self.respond(run_search(data["appraisal"],data["query"],data.get("limit",5)))
            if path.path=="/api/candidates":return self.respond(retrieval_candidates(data["appraisal"]))
            if path.path=="/api/compare":return self.respond(compare_sources(data["field_id"]))
            if path.path=="/api/extract":return self.respond(extract(data["appraisal"],data["mode"],data.get("consent",False)))
            if path.path=="/api/grade":return self.respond(grade_run(data["run_id"],data["judgments"]))
            self.respond({"error":"Unknown endpoint"},404)
        except Exception as error:self.respond({"error":str(error)},400)
    def log_message(self,fmt,*args):
        sys.stderr.write("AccessIQ: "+fmt%args+"\n")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8501)
    args=parser.parse_args()
    server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    print(f"AccessIQ listening at http://127.0.0.1:{args.port}",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=="__main__":main()
