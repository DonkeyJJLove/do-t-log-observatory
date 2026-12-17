"""D8: crossed vectorized ingest and lazy classifier with a common real Collector.
No final holdout, raw parser, security actor attribution, or operational R21 gate.
"""
from __future__ import annotations
import argparse, base64, hashlib, http.client, json, os, random, socket, struct
import statistics, subprocess, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits
from observer import Observer
from r21_d6c_factorized import run

ARCHIVE_SHA="e8a6ff7207221f7db70772c3eb9fdacee8d90153c8809fb34cfc2bf3037b02b2"
BINARY_SHA="dff957fc7b30ba9dbd778cb2703338c8fdf002b31b07d5b4b5fdc5b79f99d449"
METHODS=("row_eager","row_lazy","vector_eager","vector_lazy")
ROW_DTYPE=np.dtype([("id","<u4"),("token","<i2",(24,)),("time","<i8",(24,))])
ROW=4+24*2+24*8

def digest(data): return hashlib.sha256(data).hexdigest()

def proc_cpu(pid):
    fields=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()
    return (int(fields[11])+int(fields[12]))*1e9/os.sysconf("SC_CLK_TCK")

def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]

def payloads(token,times,chunk):
    records=[]
    for i,(x,t) in enumerate(zip(token,times)):
        data=struct.pack("<I",i)+x.astype("<i2").tobytes()+t.astype("<i8").tobytes()
        records.append({"body":{"bytesValue":base64.b64encode(data).decode("ascii")}})
    return [json.dumps({"resourceLogs":[{"scopeLogs":[{"logRecords":records[i:i+chunk]}]}]},separators=(",",":")).encode()
            for i in range(0,len(records),chunk)]

class Sink:
    def __init__(self,n):
        self.n=n;self.reset()
    def reset(self):
        self.token=np.empty((self.n,24),dtype="<i2")
        self.times=np.empty((self.n,24),dtype="<i8")
        self.seen=np.zeros(self.n,bool);self.bytes=0;self.requests=0;self.errors=[]
    def accept(self,body):
        self.bytes+=len(body);self.requests+=1
        for r in json.loads(body)["resourceLogs"]:
            for scope in r["scopeLogs"]:
                for record in scope["logRecords"]:
                    raw=base64.b64decode(record["body"]["bytesValue"],validate=True)
                    if len(raw)!=ROW: raise ValueError("record size")
                    i=struct.unpack_from("<I",raw)[0]
                    if i>=self.n or self.seen[i]:raise ValueError("duplicate or out of range")
                    self.token[i]=np.frombuffer(raw,dtype="<i2",count=24,offset=4)
                    self.times[i]=np.frombuffer(raw,dtype="<i8",count=24,offset=52)
                    self.seen[i]=True

class VectorSink(Sink):
    """Same accepted input and rejection rules, vectorized typed row conversion."""
    def accept(self,body):
        self.bytes+=len(body);self.requests+=1
        decoded=[]
        for r in json.loads(body)["resourceLogs"]:
            for scope in r["scopeLogs"]:
                for record in scope["logRecords"]:
                    raw=base64.b64decode(record["body"]["bytesValue"],validate=True)
                    if len(raw)!=ROW:raise ValueError("record size")
                    decoded.append(raw)
        rows=np.frombuffer(b"".join(decoded),dtype=ROW_DTYPE)
        ids=rows["id"]
        if len(ids) and (ids.max()>=self.n or len(np.unique(ids))!=len(ids) or self.seen[ids].any()):
            raise ValueError("duplicate or out of range")
        self.token[ids]=rows["token"];self.times[ids]=rows["time"];self.seen[ids]=True

class SwitchSink:
    """One HTTP endpoint, two independently resettable decoders."""
    def __init__(self,n):
        self.implementations={"row":Sink(n),"vector":VectorSink(n)}
        self.current=self.implementations["row"]
    def select(self,name):
        self.current=self.implementations[name]
    def __getattr__(self,name):
        return getattr(self.current,name)


def handler(sink):
    class Handler(BaseHTTPRequestHandler):
        protocol_version="HTTP/1.1"
        def setup(self):
            self.request.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
            super().setup()
        def log_message(self,*a):pass
        def do_POST(self):
            try:
                if self.path!="/v1/logs":raise ValueError("unexpected path")
                if self.headers.get("Content-Encoding","identity")!="identity":raise ValueError("unexpected compression")
                if self.headers.get("Content-Type","").split(";")[0]!="application/json":raise ValueError("unexpected content type")
                length=int(self.headers["Content-Length"])
                if not 0<length<16_000_000:raise ValueError("unexpected content length")
                sink.accept(self.rfile.read(length));status=200;body=b"{}"
            except Exception as e:
                sink.errors.append(repr(e));status=400;body=b"{}"
            self.send_response(status);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
    return Handler

def config(rx,tx):
    return f"""receivers:
  otlp:
    protocols:
      http:
        endpoint: 127.0.0.1:{rx}
exporters:
  otlp_http:
    endpoint: http://127.0.0.1:{tx}
    encoding: json
    compression: none
    sending_queue:
      enabled: false
    retry_on_failure:
      enabled: false
service:
  telemetry:
    logs:
      level: error
    metrics:
      level: none
  pipelines:
    logs:
      receivers: [otlp]
      exporters: [otlp_http]
"""

def transmit(payload,rx):
    conn=http.client.HTTPConnection("127.0.0.1",rx,timeout=30)
    try:
        for body in payload:
            conn.request("POST","/v1/logs",body,{"Content-Type":"application/json"})
            res=conn.getresponse();data=res.read()
            if res.status!=200:raise ValueError(f"Collector {res.status}: {data[:1000]!r}")
            if data:
                partial=json.loads(data).get("partialSuccess",{})
                if int(partial.get("rejectedLogRecords",0))!=0 or partial.get("errorMessage"):raise ValueError(partial)
    finally:conn.close()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,required=True);p.add_argument("--models",type=Path,required=True)
    p.add_argument("--collector",type=Path,required=True);p.add_argument("--role",choices=("tune","test"),required=True)
    p.add_argument("--repeats",type=int,default=16);p.add_argument("--loops",type=int,default=6);p.add_argument("--batch",type=int,default=512)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    binary=a.collector.resolve()
    if digest(binary.read_bytes())!=BINARY_SHA:raise ValueError("Collector binary integrity")
    freeze=json.loads((a.models/"hdfs-freeze.json").read_text());model_path=a.models/freeze["model"]
    if digest(model_path.read_bytes())!=freeze["sha256"]:raise ValueError("model integrity")
    model=Observer(json.loads(model_path.read_text()))
    with np.load(a.data/"hdfs-key.npz") as f:
        ids=np.flatnonzero(f["role"]=={"tune":1,"test":2}[a.role]);y=f["y"][ids].astype(bool)
    with np.load(a.data/"hdfs.npz") as f: token,times=f["token"][ids],f["time"][ids]
    payload=payloads(token,times,a.batch);payload_sha=digest(b"".join(payload));sink=SwitchSink(len(ids))
    server=HTTPServer(("127.0.0.1",0),handler(sink));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    rx=port();cfg=config(rx,server.server_address[1])
    rows=[];rng=random.Random(20261217)
    try:
        with tempfile.TemporaryDirectory(prefix="r21-d7-") as work:
            conf=Path(work)/"config.yaml";conf.write_text(cfg)
            with (Path(work)/"collector.log").open("w+") as log:
                proc=subprocess.Popen([str(binary),"--config",str(conf)],stdout=log,stderr=log,env={**os.environ,"GOMAXPROCS":"1"})
                try:
                    for _ in range(150):
                        if proc.poll() is not None:
                            log.seek(0);raise RuntimeError(log.read())
                        try:
                            with socket.create_connection(("127.0.0.1",rx),timeout=.1):break
                        except OSError:time.sleep(.05)
                    else:raise RuntimeError("Collector startup timeout")
                    with threadpool_limits(limits=1):
                        ref=model.probability(2,token,times)
                        pred=model.vote(2,token,times)
                        def attempt(method,loops=a.loops):
                            decoder,policy=method.split("_");sink.select(decoder)
                            collector_start=proc_cpu(proc.pid);cpu_start=time.process_time_ns();wall_start=time.perf_counter_ns()
                            analyzer_wall=analyzer_cpu=0;total_bytes=total_requests=0
                            for _ in range(loops):
                                sink.reset()
                                transmit(payload,rx)
                                if sink.errors or not sink.seen.all():raise RuntimeError({"received":int(sink.seen.sum()),"errors":sink.errors})
                                if not np.array_equal(token,sink.token) or not np.array_equal(times,sink.times):raise ValueError("input mismatch")
                                analyzer_cpu_start=time.process_time_ns();analyzer_wall_start=time.perf_counter_ns()
                                out,work=run(model,sink.token,sink.times,policy+"_factorized")
                                analyzer_wall+=time.perf_counter_ns()-analyzer_wall_start;analyzer_cpu+=time.process_time_ns()-analyzer_cpu_start
                                if not np.array_equal(ref,out):raise ValueError("output mismatch")
                                total_bytes+=sink.bytes;total_requests+=sink.requests
                            wall=time.perf_counter_ns()-wall_start;python_cpu=time.process_time_ns()-cpu_start;collector_cpu=proc_cpu(proc.pid)-collector_start
                            return {"method":method,"wall_ns":wall/loops,"python_cpu_ns":python_cpu/loops,"collector_cpu_ns":collector_cpu/loops,
                                    "combined_cpu_ns":(python_cpu+collector_cpu)/loops,"classifier_cpu_ns":analyzer_cpu/loops,
                                    "classifier_wall_ns":analyzer_wall/loops,"received":len(ids)*loops,"exported_json_bytes":total_bytes,
                                    "export_requests":total_requests,"work":work}
                        for method in METHODS:attempt(method,1)
                        for repeat in range(a.repeats):
                            order=list(METHODS);rng.shuffle(order)
                            trial={m:attempt(m) for m in order}
                            rows.append({"repeat":repeat,"order":order,"arms":trial})
                            print(json.dumps({"repeat":repeat,"cpu_ms":{m:round(trial[m]["combined_cpu_ns"]/1e6,2) for m in order}}),flush=True)
                finally:
                    proc.terminate()
                    try:proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    finally:server.shutdown();server.server_close();thread.join(timeout=3)
    metrics=("combined_cpu_ns","wall_ns","classifier_cpu_ns","python_cpu_ns","collector_cpu_ns")
    med={m:{k:statistics.median(r["arms"][m][k] for r in rows) for k in metrics} for m in METHODS}
    paired={}
    for baseline in METHODS[:-1]:
        paired[baseline]={}
        for k in metrics[:3]:
            vals=[1-r["arms"]["vector_lazy"][k]/r["arms"][baseline][k] for r in rows]
            paired[baseline][k]={"median":statistics.median(vals),"min":min(vals),"max":max(vals),"positive_count":sum(v>0 for v in vals)}
    crossed={}
    for first,second in [("row_eager","vector_eager"),("row_lazy","vector_lazy"),("row_eager","row_lazy"),("vector_eager","vector_lazy")]:
        vals=[1-r["arms"][second]["combined_cpu_ns"]/r["arms"][first]["combined_cpu_ns"] for r in rows]
        crossed[first+"->"+second]={"median":statistics.median(vals),"min":min(vals),"max":max(vals),"positive_count":sum(v>0 for v in vals)}
    result={"crossed_cpu":crossed,"study":"R21-D8","status":"DEVELOPMENT_REPLAY_NOT_FINAL_HOLDOUT","role":a.role,"collector_version":"0.167.0",
            "collector_archive_sha256":ARCHIVE_SHA,"collector_binary_sha256":BINARY_SHA,"model_sha256":freeze["sha256"],
            "runner_sha256":digest(Path(__file__).read_bytes()),"d6c_sha256":digest(Path(__import__("r21_d6c_factorized").__file__).read_bytes()),
            "config_template":config(4318,14318),"payload_sha256":payload_sha,"payload_bytes":sum(map(len,payload)),
            "units":len(ids),"events":int((token>0).sum()),"input_mismatches":0,"probability_mismatches":0,
            "probability_sha256":digest(ref.astype("<f8").tobytes()),"fp":int((pred&~y).sum()),"fn":int((~pred&y).sum()),
            "positives":int(y.sum()),"negatives":int((~y).sum()),"repeats":a.repeats,"loops_per_block":a.loops,"batch":a.batch,"medians_ns":med,
            "paired_savings":paired,"measurements":rows,"collector_cpu_clock_ticks_per_sec":os.sysconf("SC_CLK_TCK")}
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("measurements","config_template")},sort_keys=True))
if __name__=="__main__":main()
