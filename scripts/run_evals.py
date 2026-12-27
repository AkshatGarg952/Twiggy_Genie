"""Small repeatable REST evaluation harness; accepts case JSON supplied by the project owner."""
import argparse, csv, json, time, statistics
from pathlib import Path
import httpx

def path_value(value, path):
    for part in path.split(".") if path else []:
        value=value[int(part)] if isinstance(value,list) else value[part]
    return value

def check_expectations(payload, checks):
    for check in checks:
        actual=path_value(payload,check["path"])
        if "equals" in check and actual!=check["equals"]: return f"{check['path']}: expected {check['equals']!r}, got {actual!r}"
        if "one_of" in check and actual not in check["one_of"]: return f"{check['path']}: value outside expected options"
    return ""

def main():
    p=argparse.ArgumentParser(); p.add_argument("--base-url",default="http://localhost:8000"); p.add_argument("--cases",required=True,help="JSON cases with id, profile, and turns [{method,path,json,accepted_status,expect}]"); p.add_argument("--output",default="eval-results"); args=p.parse_args()
    cases=json.loads(Path(args.cases).read_text(encoding="utf-8")); results=[]
    with httpx.Client(base_url=args.base_url,timeout=30) as client:
        for case in cases:
            start=time.perf_counter(); token=client.post("/api/eval/token",json=case.get("profile",{})).json()["token"]; headers={"Authorization":f"Bearer {token}"}; ok=True; reason=""
            calls=0
            for step in case.get("turns",[]):
                response=client.request(step.get("method","GET"),step["path"],headers=headers,json=step.get("json"));calls+=1
                if response.status_code not in step.get("accepted_status",[200]): ok=False;reason=f"{step['path']}: HTTP {response.status_code}";break
                checks=check_expectations(response.json(),step.get("expect",[]))
                if checks: ok=False;reason=f"{step['path']}: {checks}";break
            results.append({"id":case["id"],"passed":ok,"reason":reason,"requests":calls,"latency_seconds":round(time.perf_counter()-start,3)})
    output=Path(args.output);output.mkdir(parents=True,exist_ok=True);(output/"results.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
    with (output/"results.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=results[0].keys() if results else ["id","passed","reason","latency_seconds"]);w.writeheader();w.writerows(results)
    latencies=sorted(r["latency_seconds"] for r in results)
    report={"passed":sum(r["passed"] for r in results),"total":len(results),"constraint_violations":[r["id"] for r in results if not r["passed"]],"average_requests_per_case":round(statistics.mean(r["requests"] for r in results),2) if results else 0,"latency_mean_seconds":round(statistics.mean(latencies),3) if latencies else 0,"latency_p95_seconds":latencies[min(len(latencies)-1,int(0.95*len(latencies)))] if latencies else 0,"token_usage":None,"estimated_model_cost":None,"results":str(output.resolve())}
    (output/"summary.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
