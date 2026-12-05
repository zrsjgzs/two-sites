"""M2 收口基线 manifest 生成器。

产出：tests/manifests/m2_baseline_manifest.json
内容：逐文件测试节点 ID（＝断言意图）＋各文件节点数＋总计＋当前版本号＋fixture 清单。
里程碑冻结：此后任何报告 manifest 有差，附逐条 diff（增/删/移）。
VCS 到位前以本 manifest 代 diff 基线。
"""
import subprocess, json, os, glob, re

_BASE = os.path.dirname(os.path.abspath(__file__))
API = _BASE
TESTS = os.path.join(_BASE, "tests")
ROOT = _BASE
MANIFEST_DIR = os.path.join(TESTS, "manifests")
os.makedirs(MANIFEST_DIR, exist_ok=True)

# 已知脚本式文件（顶层 sys.exit，非 pytest 收集）
SCRIPT_STYLE = {
    "test_dingju.py", "test_paipan.py",
    "test_liuren_sanchuan.py", "test_liuren_data.py",
    "test_biji.py", "test_ershiba.py",
    "test_liuren_paipan.py", "test_tiande.py",
}


def collect_nodes(path):
    try:
        out = subprocess.run(
            ["python3.11", "-m", "pytest", path, "--co", "-q"],
            cwd=os.path.dirname(path), capture_output=True, text=True, timeout=180)
    except Exception as e:  # noqa
        return None, str(e)
    nodes = [l.strip() for l in out.stdout.splitlines() if "::" in l]
    return nodes, (out.stderr.strip()[:200] if nodes is None else None)


def run_script(path):
    try:
        out = subprocess.run(["python3.11", path], cwd=os.path.dirname(path),
                             capture_output=True, text=True, timeout=180)
        tail = "\n".join(out.stdout.strip().splitlines()[-2:])
        return out.returncode == 0, tail
    except Exception as e:  # noqa
        return False, str(e)


def get_version():
    ver = {}
    mp = os.path.join(API, "main.py")
    if os.path.exists(mp):
        txt = open(mp, encoding="utf-8").read()
        m = re.search(r'LIUREN_ALGO_VERSION\s*=\s*"([^"]+)"', txt)
        if m:
            ver["LIUREN_ALGO_VERSION"] = m.group(1)
    return ver


files = sorted(glob.glob(os.path.join(API, "test_*.py"))) + \
        sorted(glob.glob(os.path.join(TESTS, "test_*.py")))

manifest = {
    "title": "M2 收口基线 manifest（里程碑冻结）",
    "generated_at_note": "M3 开工令 A 项产出；此后以本文件为 diff 基线",
    "files": {},
    "script_style_run": {},
    "fixtures": [],
    "version": {},
    "totals": {},
}

total_pytest_nodes = 0
for f in files:
    base = os.path.basename(f)
    nodes, err = collect_nodes(f)
    if nodes is None:
        manifest["files"][base] = {"mode": "error", "detail": err}
        continue
    if base in SCRIPT_STYLE or len(nodes) == 0:
        ok, tail = run_script(f)
        manifest["script_style_run"][base] = {
            "mode": "script-run",
            "collected": 0,
            "run_pass": ok,
            "tail": tail,
            "note": "脚本式文件（顶层 sys.exit），非 pytest 收集；运行验证见 run_pass",
        }
        continue
    ids = [n.split("::", 1)[1] for n in nodes]
    manifest["files"][base] = {"mode": "pytest", "node_count": len(ids), "node_ids": ids}
    total_pytest_nodes += len(ids)

# fixtures
fx = sorted(glob.glob(os.path.join(TESTS, "fixtures", "*.json")))
manifest["fixtures"] = [os.path.relpath(p, ROOT) for p in fx]

manifest["version"] = get_version()
manifest["totals"] = {
    "pytest_files": sum(1 for v in manifest["files"].values() if v.get("mode") == "pytest"),
    "pytest_nodes": total_pytest_nodes,
    "script_style_files": len(manifest["script_style_run"]),
    "fixtures": len(manifest["fixtures"]),
}

out_path = os.path.join(MANIFEST_DIR, "m2_baseline_manifest.json")
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(manifest, fh, ensure_ascii=False, indent=2)

print("manifest ->", out_path)
print("pytest_nodes total:", total_pytest_nodes)
print("pytest_files:", manifest["totals"]["pytest_files"])
print("script_style_files:", manifest["totals"]["script_style_files"])
print("fixtures:", manifest["fixtures"])
print("version:", manifest["version"])
