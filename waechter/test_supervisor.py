import os,sys,json,subprocess,time,http.client,http.server,threading,tempfile,socket,stat,hashlib,datetime,platform
from pathlib import Path
SRC=Path(sys.argv[1]).resolve(); T=Path(tempfile.mkdtemp()); tok="t"*32
res=[]
def ck(f,name,ok,ist): res.append({"fund":f,"pruefung":name,"ergebnis":"BESTANDEN" if ok else "FEHLER","ist":str(ist)[:200]}); print(res[-1]["ergebnis"],f,name,"|",str(ist)[:90])
def req(port,m,p,b=None,h=None,raw=None):
    c=http.client.HTTPConnection("127.0.0.1",port,timeout=15); c.request(m,p,raw if raw is not None else (json.dumps(b) if b is not None else None),h or {}); x=c.getresponse(); d=x.read().decode()
    return x.status,x.getheader("Access-Control-Allow-Origin"),(json.loads(d) if d else None)
def free():
    s=socket.socket(); s.bind(("127.0.0.1",0)); p=s.getsockname()[1]; s.close(); return p
def start(extra):
    e={"PATH":os.environ["PATH"],"HOME":str(T),"WORKSPACE_ROOT":str(T/"ws"),**extra}
    p=subprocess.Popen([sys.executable,str(SRC)],env=e,stderr=subprocess.PIPE,text=True)
    port=e.get("SUPERVISOR_PORT","8788"); port=int(port) if port.isdigit() else 0
    for _ in range(60):
        if p.poll() is not None: break
        try: req(port,"GET","/health"); break
        except OSError: time.sleep(.1)
    return p,port
A={"Authorization":"Bearer "+tok}
pt=free(); p,port=start({"SUPERVISOR_PORT":str(pt),"TASK_WORKERS":"2","CLAUDE_MODEL":"probe-modell","ANTHROPIC_API_KEY":"platzhalter","SUPERVISOR_TOKEN":tok})
s,_,d=req(port,"GET","/supervisor/status",h=A)
ck("F1","Port, Worker, Modell und Schlüssel aus Umgebung",(d["workers"],d["model"],d["api_key_set"])==(2,"probe-modell",True),f"Port {port}, {d['workers']} Worker, {d['model']}, Schlüssel gesetzt: {d['api_key_set']}")
ck("F3","/health ohne Token",req(port,"GET","/health")[0]==200,200)
for m,u in [("GET","/tasks"),("GET","/task/x"),("GET","/report"),("GET","/supervisor/status"),("GET","/supervisor/logs"),("POST","/task"),("POST","/tool/exec"),("DELETE","/task/x")]:
    st=req(port,m,u,{"tool":"file_write","input":{"path":"a","content":"x"},"prompt":"x"} if m=="POST" else None)[0]
    ck("F3",f"{m} {u} ohne Token",st==401,st)
ck("F3","keine Datei ohne Token geschrieben",not (T/"ws/a").exists(),"nicht vorhanden")
ck("F3","falsches Token",req(port,"GET","/tasks",h={"Authorization":"Bearer falsch"})[0]==401,401)
x=req(port,"GET","/health",h={"Origin":"null"})[1]; ck("F3","Herkunft null nicht erlaubt",x is None,x)
def ex(t,i): return req(port,"POST","/tool/exec",{"tool":t,"input":i},A)[2]
ck("F3","Schreiben und Lesen mit Token",ex("file_write",{"path":"b.txt","content":"hallo"})["true_access"] and ex("file_read",{"path":"b.txt"}).get("content")=="hallo","hallo")
r=ex("file_read",{"path":"../../../etc/passwd"}); ck("Bestand","Ausbruch aus Arbeitsordner gesperrt",r.get("restricted") is True,r.get("error"))
r=req(port,"POST","/tool/exec",{"tool":"shell_exec","input":{"command":"id"}},A); ck("Bestand","Shell gesperrt",r[0]==400,r[2]["error"])
ck("Bestand","ungültiges JSON ergibt 400",req(port,"POST","/task",h=A,raw="{")[0]==400,400)
for u in ["http://127.0.0.1/","http://169.254.169.254/","http://[::ffff:127.0.0.1]/","http://[::1]/","http://10.0.0.1/","file:///etc/passwd"]:
    r=ex("http_get",{"url":u}); ck("F2","gesperrt: "+u,r["true_access"] is False and ("blocked" in r["error"] or "Only absolute" in r["error"]),r["error"])
p.terminate(); ck("Bestand","sauberes Beenden",p.wait(10)==0,p.returncode)
p,port=start({"SUPERVISOR_PORT":"abc","SUPERVISOR_TOKEN":tok}); ck("F1","ungültiger Port wird abgelehnt",p.wait(10)!=0,p.stderr.read().strip()[-80:])
p,port=start({"SUPERVISOR_TOKEN":"kurz"}); ck("F3","zu kurzes Token wird abgelehnt",p.wait(10)!=0,p.stderr.read().strip()[-80:])
pt=free(); p,port=start({"SUPERVISOR_PORT":str(pt)}); f=T/".supervisor_agent/token"; g=f.read_text()
ck("F3","Token automatisch erzeugt, nur Eigentümer",stat.S_IMODE(f.stat().st_mode)==0o600 and req(port,"GET","/tasks",h={"Authorization":"Bearer "+g})[0]==200,oct(stat.S_IMODE(f.stat().st_mode)))
p.terminate(); err=p.communicate(timeout=10)[1]; ck("F3","Token steht nicht im Protokoll",g not in err,"nicht enthalten")
# im Prozess: Umleitung, DNS-Wechsel, Agentenlauf
os.environ.update(HOME=str(T),WORKSPACE_ROOT=str(T/"ws"),SUPERVISOR_TOKEN=tok,ANTHROPIC_API_KEY="platzhalter")
import importlib.util
sp=importlib.util.spec_from_file_location("sup",SRC); sup=importlib.util.module_from_spec(sp); sp.loader.exec_module(sup)
import logging; logging.disable(50)
ck("F6","Standardmodell nicht mehr eingestellt",sup.CLAUDE_MODEL=="claude-sonnet-5-5",sup.CLAUDE_MODEL)
seen=[]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        seen.append((self.path,dict(self.headers)))
        loc={"/a":f"http://intern.test:{hp}/intern","/b":f"http://zwei.test:{hp}/ok","/c":f"http://eins.test:{hp}/ok","/d":"file:///etc/passwd"}.get(self.path)
        self.send_response(302 if loc else 200)
        if loc: self.send_header("Location",loc)
        self.end_headers()
        if not loc: self.wfile.write(b"INHALT")
h=http.server.ThreadingHTTPServer(("127.0.0.1",0),H); hp=h.server_address[1]; threading.Thread(target=h.serve_forever,daemon=True).start()
PUB={"eins.test":"93.184.216.34","zwei.test":"93.184.216.34","intern.test":"127.0.0.1"}; flip=[]
rg,rc=socket.getaddrinfo,socket.create_connection
def ga(host,port,*a,**k):
    if host=="wechsel.test": flip.append(1); ip="93.184.216.34" if len(flip)==1 else "127.0.0.1"
    elif host in PUB: ip=PUB[host]
    else: return rg(host,port,*a,**k)
    return [(socket.AF_INET,socket.SOCK_STREAM,6,"",(ip,port))]
dial=[]
def cc(addr,*a,**k):
    dial.append(addr[0]); return rc(("127.0.0.1",addr[1]) if addr[0]=="93.184.216.34" else addr,*a,**k)
socket.getaddrinfo,socket.create_connection=ga,cc
G=lambda q,host="eins.test":sup._exec_http_get(f"http://{host}:{hp}{q}",headers={"X-Api-Key":"geheim"})
r=G("/a"); ck("F2","Umleitung auf interne Adresse gesperrt",not r["true_access"] and "blocked" in r["error"] and "/intern" not in [q for q,_ in seen],r.get("error"))
r=G("/d"); ck("F2","Umleitung auf file: gesperrt",not r["true_access"],r.get("error"))
r=G("/b"); ck("F2","erlaubte Umleitung, eigene Header entfernt",r.get("body")=="INHALT" and "geheim" not in str(seen[-1]),"Inhalt geliefert, Header entfernt")
r=G("/c"); ck("F2","gleiche Herkunft behält Header",r.get("body")=="INHALT" and "geheim" in str(seen[-1]),"Header erhalten")
n=len(dial); r=G("/ok","wechsel.test"); ck("F2","DNS-Wechsel nach Prüfung gesperrt",not r["true_access"] and len(dial)==n,r.get("error"))
socket.getaddrinfo,socket.create_connection=rg,rc
ans=[{"stop_reason":"tool_use","content":[{"type":"tool_use","id":"1","name":"file_write","input":{"path":"agent.txt","content":"fertig"}}]},{"stop_reason":"end_turn","content":[{"type":"text","text":'{"status":"completed","summary":"ok","data":{}}'}]}]
sent=[]
class FR:
    status=200
    def __init__(s,b): s.b=b
    def read(s): return json.dumps(s.b).encode()
    def getheader(s,*a): return ""
class FC:
    def __init__(s,*a,**k): pass
    def request(s,m,u,body=None,headers=None): sent.append((json.loads(body)["model"],bool(headers["x-api-key"])))
    def getresponse(s): return FR(ans.pop(0))
    def close(s): pass
o=http.client.HTTPSConnection; http.client.HTTPSConnection=FC
sup.start_workers(); srv=sup.SupervisorServer(("127.0.0.1",0),sup.SupervisorHandler); threading.Thread(target=srv.serve_forever,daemon=True).start(); q=srv.server_address[1]
s,_,d=req(q,"POST","/task",{"prompt":"Test"},A)
for _ in range(50):
    t=req(q,"GET","/task/"+d["task_id"],h=A)[2]
    if t["status"] not in("queued","running"): break
    time.sleep(.1)
http.client.HTTPSConnection=o
ck("F1","Auftrag läuft durch (nachgebildete API)",s==201 and t["status"]=="completed" and (T/"ws/agent.txt").read_text()=="fertig",f"HTTP {s}, {t['status']}, Modell {sent[0][0]}")
orig=sup._call_anthropic
W={"type":"tool_use","id":"9","name":"file_write","input":{"path":"halb.txt","content":"halb"}}
J='{"status":"completed","summary":"ok","data":{}}'
for name,sr,c,soll in [("Teiltext bei max_tokens","max_tokens",[{"type":"text","text":"Der Bericht beginnt"}],"partial"),
  ("Modell behauptet completed bei max_tokens","max_tokens",[{"type":"text","text":J}],"partial"),
  ("abgeschnittener Werkzeugaufruf wird nicht ausgeführt","max_tokens",[W],"partial"),
  ("leere Ablehnung","refusal",[],"failed"),("leere Antwort","end_turn",[],"partial"),
  ("Kontextfenster überschritten","model_context_window_exceeded",[{"type":"text","text":"x"}],"partial"),
  ("vollständige Antwort bleibt completed","end_turn",[{"type":"text","text":J}],"completed")]:
    (T/"ws/halb.txt").unlink(missing_ok=True)
    sup._call_anthropic=lambda *a,_r={"stop_reason":sr,"content":c},**k:_r
    i=sup.task_create("x"); sup.run_agent("x",i); t=sup.task_get(i)
    ck("F7",name,t["status"]==soll and t["result"]["status"]==soll and not (T/"ws/halb.txt").exists(),t["status"])
sup._call_anthropic=lambda *a,**k:{"stop_reason":"end_turn","content":[{"type":"text","text":"Kein JSON"}]}
i=sup.task_create("x"); sup.run_agent("x",i); t=sup.task_get(i)
ck("F10","Antwort ohne lesbares JSON",t["status"]=="partial" and t["result"]["summary"]=="Kein JSON",t["status"])
sup._call_anthropic=orig
# F8: API antwortet nie (lokaler Server nimmt an und schweigt)
still=socket.socket(); still.bind(("127.0.0.1",0)); still.listen(8); sp_=still.getsockname()[1]
class Stumm(http.client.HTTPConnection):
    def __init__(s,host,timeout=None): super().__init__("127.0.0.1",sp_,timeout=timeout)
o=http.client.HTTPSConnection; http.client.HTTPSConnection=Stumm; tt=sup.TASK_TIMEOUT; sup.TASK_TIMEOUT=2
i=sup.task_create("x"); t0=time.monotonic(); sup.run_agent("x",i); d=time.monotonic()-t0; t=sup.task_get(i)
ck("F8","stumme API endet zur Auftragsfrist",t["status"]=="partial" and d<4 and "timed out" in t["result"]["summary"],f"Frist 2 s, Ende nach {d:.1f} s, {t['status']}")
class Voll(FC):
    def getresponse(s):
        x=FR({}); x.status=429; x.getheader=lambda *a:"60"; return x
http.client.HTTPSConnection=Voll
i=sup.task_create("x"); t0=time.monotonic(); sup.run_agent("x",i); d=time.monotonic()-t0; t=sup.task_get(i)
ck("F8","Wartezeit 60 s überschreitet die Frist nicht",t["status"]=="partial" and d<4,f"Ende nach {d:.1f} s, {t['status']}")
http.client.HTTPSConnection=o; sup.TASK_TIMEOUT=tt; still.close()
import tracemalloc
(T/"ws/gross.bin").write_bytes(b"a"*20_000_000); tracemalloc.start(); r=sup._exec_file_read("gross.bin",max_bytes=1000); hoch=tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
ck("F9","große Datei wird nur bis zur Grenze geladen",r["truncated"] and r["size_bytes"]==20_000_000 and len(r["content"])==1000 and hoch<1_000_000,f"20 MB Datei, höchstens {hoch//1000} KB im Speicher")
bad=[r for r in res if r["ergebnis"]!="BESTANDEN"]
json.dump({"datei":SRC.name,"sha256":hashlib.sha256(SRC.read_bytes()).hexdigest(),"zeit":datetime.datetime.now().astimezone().isoformat(timespec="seconds"),"python":platform.python_version(),"gesamt":len(res),"bestanden":len(res)-len(bad),"pruefungen":res},open(sys.argv[2] if len(sys.argv)>2 else "roh.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print(len(res)-len(bad),"/",len(res)); os._exit(bool(bad))
