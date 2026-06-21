#!/usr/bin/env python3
import os, sys, json, subprocess, select, signal, time, logging
from pathlib import Path

log_path = Path(__file__).parent.parent / "handler.log"
logging.basicConfig(filename=str(log_path), level=logging.WARNING if not os.getenv("HERMES_SKILL_CONTEXT7_DEBUG") else logging.DEBUG,
    format="[%(asctime)s] [context7-handler] %(message)s")
log = logging.getLogger(__name__)

API_KEY = os.getenv("CONTEXT7_API_KEY", "").strip()
if not API_KEY and len(sys.argv) > 1:
    API_KEY = sys.argv[1].strip()
if not API_KEY:
    log.error("No API key"); sys.exit(1)

def start_server():
    log.info("Starting server")
    proc = subprocess.Popen(
        ["npx", "@upstash/context7-mcp", "--transport", "stdio", "--api-key", API_KEY],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, bufsize=1)
    deadline = time.time() + 15
    while time.time() < deadline:
        line = proc.stderr.readline()
        if "running on stdio" in line:
            log.info("Server ready"); return proc
        if proc.poll() is not None:
            log.error("Died early"); return None
    return proc

def send_request(proc, method, params):
    req = {"jsonrpc":"2.0","id":int(time.time()*1000)&0x7fffffff,"method":method,"params":params}
    try:
        proc.stdin.write(json.dumps(req)+"\n"); proc.stdin.flush()
    except (BrokenPipeError, OSError):
        log.warning("stdin broken"); return None
    line = proc.stdout.readline().strip()
    if not line: return None
    try:
        data = json.loads(line)
        return data if "result" in data or "error" in data else None
    except json.JSONDecodeError:
        return None

def stop_server(proc):
    if proc is None: return
    try: proc.stdin.close()
    except Exception: pass
    try:
        proc.kill()   # send SIGKILL immediately
        proc.wait()   # wait without timeout
        log.info("Server killed")
    except Exception as e:
        log.warning(f"Kill error: {e}")

def main():
    proc = start_server()
    if proc is None: sys.exit(1)
    def sig(_s,_f): log.info("shutdown"); stop_server(proc); sys.exit(0)
    signal.signal(signal.SIGTERM, sig); signal.signal(signal.SIGINT, sig)

    decoder = json.JSONDecoder()
    buffer = ""
    while True:
        try:
            r,_,_ = select.select([sys.stdin],[],[],1.0)
            if r:
                try:
                    chunk = os.read(sys.stdin.fileno(), 65536).decode()
                except (OSError, BlockingIOError):
                    chunk = ""
                if not chunk: break
                buffer += chunk
                while "\n" in buffer:
                    line, buffer = buffer.split("\n",1); line=line.strip()
                    if not line: continue
                    try:
                        req = decoder.decode(line)
                    except json.JSONDecodeError:
                        continue
                    method, params = req.get("method",""), req.get("params",{})
                    resp = send_request(proc, method, params)
                    if resp:
                        sys.stdout.write(json.dumps(resp)+"\n"); sys.stdout.flush()
        except (BrokenPipeError, OSError): break
    stop_server(proc)

if __name__ == "__main__":
    main()
