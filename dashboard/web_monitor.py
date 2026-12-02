#!/usr/bin/env python3
"""Web Monitor v3.4 — 全链路状态面板（含 Agent 关系 + 观测日志流）"""
import os, sys, json, time, re, math
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# 看板注册表(2026-08-29 数据根外置):registry 优先发现作业,目录扫描仅兼容兜底
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mcp"))
import paths
import registry

# kit 根与任务扫描树改运行时解析(2026-08-29 阶段6):env > md_config.json > 派生,
# 消灭机器路径硬编码,setup.sh 不再改写本文件
def _md_config():
    try:
        with open(os.path.join(paths.CODE_ROOT, "mcp", "md_config.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

_MDCFG = _md_config()
BASE = os.environ.get("MDSIM_KIT_BASE") or _MDCFG.get("local_base", "")
STATE_FILE = os.path.join(BASE, ".v3.3_state.json")
RUN_CASE_BASE = (os.environ.get("RUN_CASE_BASE") or _MDCFG.get("run_case_base")
                 or os.path.join(os.path.dirname(BASE), "程序运行-case"))
DB_FILE = os.path.join(BASE, ".v3.3_strategy_db.json")


def _kit_default_db():
    """kit 策略库文件不存在时的默认库:调 kit recover_agent.load_db()(单一事实源,
    库缺席即返回默认六策略);任何失败返回 None,图谱降级为无策略节点。"""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "recover_agent",
            os.path.join(BASE, "agents", "runtime", "v3.3", "recover_agent.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.STRATEGY_DB = DB_FILE  # 显式对齐本面板数据源,不吃 AGENT_BASE 环境
        return mod.load_db()
    except Exception:
        return None

# 主题同步:跟随 dsh 侧 dsh-home/settings.yaml 的 ui-theme.preference(dark 时对页面做调色板替换)
DSH_SETTINGS = os.path.join(paths.dsh_home(make=False), 'settings.yaml')

# ── 多主题系统 ─────────────────────────────────────────────
# 浅色系源码 hex(顺序固定,各调色板按同序给出替换目标;顺序敏感:6 位 hex 先于 3 位短形式)
_LIGHT_SRC = [
    '#ffffff', '#f5f6f7', '#0f1115', '#353638', '#61666b', '#81868c', '#43454a',
    '#e1e5ee', '#ebedf0', '#4176e6', '#679efe', '#22c55e', '#f59e0b', '#ef4444',
    '#e6faed', '#fef2f2', '#fef5e7', '#edf3fe', '#e4edfd', '#dcdfe4', '#e5e5e5',
    '#d4d4d4', 'rgba(255,255,255,.92)', 'rgba(255,255,255,.85)', '#7c3aed',
    'rgba(0,0,0,.05)', '#fff}',
]

def _mk_palette(targets):
    return list(zip(_LIGHT_SRC, targets))

_PALETTES = {
    # 深色:对齐 DSH 暗色(中性灰 #151517 底 / #1b1b1c 面板 / rgba(255,255,255,.06) 边)
    'dark': _mk_palette([
        '#1b1b1c', '#151517', '#f9fafb', '#d6d6da', '#a3a3ab', '#7a7a82', '#3a3a3e',
        '#2c2c2e', '#262628', '#6b8afd', '#93adff', '#3fe0a0', '#ffce6b', '#ff6b6b',
        '#12251d', '#2a1616', '#2a2210', '#1a2030', '#232c42', '#3a3a3e', '#3a3a3e',
        '#4a4a50', 'rgba(21,21,23,.92)', 'rgba(27,27,28,.85)', '#a78bfa',
        'rgba(0,0,0,.40)', '#1b1b1c}',
    ]),
    # 深海:深灰蓝(对齐《AI+MD智能体平台_投资介绍》暗色变量)
    'ocean': _mk_palette([
        '#141b2d', '#05070f', '#eaf0fb', '#c6d2e8', '#9aa8c4', '#7d8cab', '#3a4a74',
        '#263152', '#1e2740', '#5ea8ff', '#8fc2ff', '#3fe0a0', '#ffce6b', '#ff6b6b',
        '#0d2b22', '#2e1618', '#2e2410', '#14203c', '#1b2a4e', '#3a4a74', '#3a4a74',
        '#4a5d8f', 'rgba(5,7,15,.92)', 'rgba(20,27,45,.85)', '#b490ff',
        'rgba(0,0,0,.40)', '#141b2d}',
    ]),
    # 暗紫
    'purple': _mk_palette([
        '#1a1426', '#100c1a', '#efe9fa', '#cfc3e4', '#a394c2', '#7f6f9e', '#4a3d6e',
        '#2d2342', '#251c38', '#a78bfa', '#c4b5fd', '#3fe0a0', '#ffce6b', '#ff6b6b',
        '#14251f', '#2b161c', '#2a2113', '#241a3d', '#2f2350', '#4a3d6e', '#4a3d6e',
        '#5d4e85', 'rgba(16,12,26,.92)', 'rgba(26,20,38,.85)', '#c4b5fd',
        'rgba(0,0,0,.40)', '#1a1426}',
    ]),
    # 墨绿
    'forest': _mk_palette([
        '#12211b', '#0a1410', '#e8f4ee', '#c2d8cd', '#93b0a3', '#749184', '#35594a',
        '#1e352b', '#1a2d24', '#34d399', '#6ee7b7', '#3fe0a0', '#ffce6b', '#ff6b6b',
        '#10281e', '#2a1616', '#2a2110', '#122a20', '#18382a', '#35594a', '#35594a',
        '#47735f', 'rgba(10,20,16,.92)', 'rgba(18,33,27,.85)', '#6ee7b7',
        'rgba(0,0,0,.40)', '#12211b}',
    ]),
}

_WAVE_CSS = """body::before,body::after{content:"";position:fixed;left:0;right:0;bottom:0;height:@H@;pointer-events:none;z-index:-1;background-repeat:repeat-x;background-position:bottom;background-size:1440px 100%;}
body::before{background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1440 120'%3E%3Cpath fill='%23@C1@' fill-opacity='@O1@' d='M0,64 C240,96 480,32 720,64 C960,96 1200,32 1440,64 L1440,120 L0,120 Z'/%3E%3C/svg%3E");animation:dsh-wave 24s linear infinite;}
body::after{background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1440 120'%3E%3Cpath fill='%23@C2@' fill-opacity='@O2@' d='M0,72 C260,44 520,100 780,72 C1040,44 1240,96 1440,72 L1440,120 L0,120 Z'/%3E%3C/svg%3E");animation:dsh-wave 34s linear infinite reverse;}
@keyframes dsh-wave{from{background-position-x:0}to{background-position-x:1440px}}
"""

def _waves(c1, o1, c2, o2, h):
    return (_WAVE_CSS.replace('@C1@', c1).replace('@O1@', o1)
                     .replace('@C2@', c2).replace('@O2@', o2).replace('@H@', h))

def _wrap(body_css, wave_css):
    return '<style id="dsh-glass">' + body_css + wave_css + '</style>'

_THEME_CSS = {
    'light': _wrap(
        'html{background:#f4f6fb;}'
        'body{background:radial-gradient(1200px 800px at 20% -10%,#ffffff 0%,#f4f6fb 60%) fixed;}'
        '.card,.progress-wrap,.chart-wrap,.log-wrap,.agent-wrap{background:rgba(255,255,255,.9);'
        'backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);border-radius:10px;'
        'border-top:1px solid rgba(30,60,120,.12);border-right:1px solid rgba(30,60,120,.12);'
        'border-bottom:1px solid rgba(30,60,120,.12);box-shadow:0 6px 20px rgba(30,60,120,.08);}'
        '.agent-card,.recovery-card{background:rgba(255,255,255,.72);border:1px solid rgba(30,60,120,.10);border-radius:8px;}'
        'h1{background:linear-gradient(92deg,#2563eb,#7c3aed 75%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;}'
        '.progress-fill{box-shadow:0 0 8px rgba(37,99,235,.30);}',
        _waves('2563eb', '.13', '7c3aed', '.10', '40vh')),
    'dark': _wrap(
        'html{background:#151517;}'
        'body{background:radial-gradient(1200px 800px at 20% -10%,#1a1a1d 0%,#151517 55%) fixed;}'
        '.card,.progress-wrap,.chart-wrap,.log-wrap,.agent-wrap{background:rgba(27,27,28,.85);'
        'backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);'
        'border-top:1px solid rgba(255,255,255,.08);border-right:1px solid rgba(255,255,255,.08);'
        'border-bottom:1px solid rgba(255,255,255,.08);box-shadow:0 8px 24px rgba(0,0,0,.40);}'
        '.agent-card,.recovery-card{background:rgba(18,18,20,.6);border:1px solid rgba(255,255,255,.06);}'
        'h1{background:linear-gradient(92deg,#8fa8ff,#a78bfa 70%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;}',
        _waves('6b8afd', '.14', 'a78bfa', '.10', '40vh')),
    'ocean': _wrap(
        'html{background:#05070f;}'
        'body{background:radial-gradient(1200px 800px at 20% -10%,#0d1526 0%,#05070f 55%) fixed;}'
        '.card,.progress-wrap,.chart-wrap,.log-wrap,.agent-wrap{background:rgba(20,27,45,.72);'
        'backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);'
        'border-top:1px solid rgba(90,120,200,.22);border-right:1px solid rgba(90,120,200,.22);'
        'border-bottom:1px solid rgba(90,120,200,.22);box-shadow:0 8px 24px rgba(0,0,0,.35);}'
        '.agent-card,.recovery-card{background:rgba(14,20,36,.6);border:1px solid rgba(90,120,200,.16);}'
        'h1{background:linear-gradient(92deg,#7db9ff,#b490ff 70%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;}',
        _waves('5ea8ff', '.20', 'b490ff', '.15', '44vh')),
    'purple': _wrap(
        'html{background:#100c1a;}'
        'body{background:radial-gradient(1200px 800px at 20% -10%,#1c1430 0%,#100c1a 55%) fixed;}'
        '.card,.progress-wrap,.chart-wrap,.log-wrap,.agent-wrap{background:rgba(26,20,38,.72);'
        'backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);'
        'border-top:1px solid rgba(167,139,250,.20);border-right:1px solid rgba(167,139,250,.20);'
        'border-bottom:1px solid rgba(167,139,250,.20);box-shadow:0 8px 24px rgba(0,0,0,.35);}'
        '.agent-card,.recovery-card{background:rgba(18,13,28,.6);border:1px solid rgba(167,139,250,.14);}'
        'h1{background:linear-gradient(92deg,#c4b5fd,#f0abfc 70%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;}',
        _waves('a78bfa', '.18', 'f0abfc', '.13', '42vh')),
    'forest': _wrap(
        'html{background:#0a1410;}'
        'body{background:radial-gradient(1200px 800px at 20% -10%,#10231a 0%,#0a1410 55%) fixed;}'
        '.card,.progress-wrap,.chart-wrap,.log-wrap,.agent-wrap{background:rgba(18,33,27,.72);'
        'backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);'
        'border-top:1px solid rgba(52,211,153,.18);border-right:1px solid rgba(52,211,153,.18);'
        'border-bottom:1px solid rgba(52,211,153,.18);box-shadow:0 8px 24px rgba(0,0,0,.35);}'
        '.agent-card,.recovery-card{background:rgba(12,24,18,.6);border:1px solid rgba(52,211,153,.13);}'
        'h1{background:linear-gradient(92deg,#6ee7b7,#3fd4dc 70%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;}',
        _waves('34d399', '.16', '3fd4dc', '.12', '42vh')),
}

def _dsh_theme():
    try:
        with open(DSH_SETTINGS, encoding='utf-8') as f:
            m = re.search(r'ui-theme:\s*\n\s*preference:\s*(\w+)', f.read())
            return m.group(1).lower() if m else 'light'
    except Exception:
        return 'light'

def _effective_theme(cookie_header=''):
    pref = 'auto'
    if cookie_header:
        m = re.search(r'dash-theme=([\w-]+)', cookie_header)
        if m:
            pref = m.group(1)
    if pref in _THEME_CSS:
        return pref
    return 'dark' if _dsh_theme() == 'dark' else 'light'

def _apply_theme(html, cookie_header=''):
    theme = _effective_theme(cookie_header)
    if '<meta name="dsh-theme"' not in html and '</head>' in html:
        html = html.replace('</head>', '<meta name="dsh-theme" content="%s"></head>' % theme, 1)
    for old, new in _PALETTES.get(theme, []):
        html = html.replace(old, new)
    css = _THEME_CSS.get(theme)
    if css and '</head>' in html and 'id="dsh-glass"' not in html:
        html = html.replace('</head>', css + '</head>', 1)
    return html

def _current_prod_dir():
    """每次从 state 读取当前任务的 prod_dir，实现看板与工作区解耦。"""
    try:
        with open(STATE_FILE) as f:
            return json.load(f).get("task", {}).get("prod_dir", os.path.join(BASE, "production/small_verify_2600"))
    except Exception:
        return os.path.join(BASE, "production/small_verify_2600")

SCHEDULE = [
    (0,       100000,  300.0, 300.0),
    (100000,  400000,  300.0, 600.0),
    (400000,  700000,  600.0, 900.0),
    (700000,  1000000, 900.0, 1200.0),
    (1000000, 1350000, 1200.0, 1200.0),
]
TOTAL_STEPS = 1350000

def _effective_schedule(prod_dir=None):
    """温度程序按项目取(paths.load_schedule 读 md_config.json);配置缺失/写坏回退本模块
    内置斜坡(与 canonical 同值,仅作断配置兜底)。prod_dir → project 经 registry 反查,
    两侧 realpath 归一(symlink/尾斜杠别名不得漏项目,四轮对抗 N2)。"""
    project = None
    if prod_dir:
        rp = os.path.realpath(prod_dir)
        try:
            for j in registry.load()["jobs"]:
                jp = j.get("prod_dir")
                if jp and os.path.realpath(jp) == rp:
                    project = j.get("project")
                    break
        except Exception:
            pass
    return paths.load_schedule(project) or SCHEDULE

def parse_kinetic_stages(prod_dir):
    """解析 production.in / production_slow.in 中的阶段注释 (# Stage X: ...) 和对应的 run 步长"""
    for inp_name in ("production_slow.in", "production.in"):
        inp_path = os.path.join(prod_dir, inp_name)
        if os.path.exists(inp_path):
            break
    else:
        return []
    try:
        with open(inp_path) as f:
            lines = f.readlines()
        stages = []
        current_stage = None
        for line in lines:
            line_stripped = line.strip()
            # 匹配阶段注释，如 # Stage 1: NVT equilibration 或 # ==================== Stage 2: NVT hold at 1200K ====================
            m = re.match(r'#+\s*(Stage\s*\d+.*?)(?:\s*=+\s*)?$', line_stripped, re.I)
            if m:
                current_stage = m.group(1).strip()
            if line_stripped.lower().startswith('run ') and current_stage:
                try:
                    nsteps = int(line_stripped.split()[1])
                    stages.append((current_stage, nsteps))
                    current_stage = None
                except Exception:
                    pass
        return stages
    except Exception:
        return []

def current_kinetic_stage(prod_dir, step):
    """根据当前 step 判断处于 production.in 的哪个动力学阶段"""
    stages = parse_kinetic_stages(prod_dir)
    if not stages:
        return {"stage": "UNKNOWN", "stage_desc": "", "stage_progress": "0/0", "stage_target": ""}
    cumulative = 0
    for idx, (name, nsteps) in enumerate(stages):
        cumulative += nsteps
        if step <= cumulative:
            progress = f"{step}/{cumulative}"
            return {
                "stage": name,
                "stage_desc": f"阶段 {idx+1}/{len(stages)}",
                "stage_progress": progress,
                "stage_target": f"run {nsteps}"
            }
    # 超出最后阶段
    return {
        "stage": stages[-1][0],
        "stage_desc": f"阶段 {len(stages)}/{len(stages)}",
        "stage_progress": f"{step}/{cumulative}",
        "stage_target": "completed"
    }

def target_temp(step, schedule=None):
    sched = schedule or SCHEDULE
    for s, e, ts, te in sched:
        if s <= step <= e:
            return ts if e == s else ts + (step - s) / (e - s) * (te - ts)
    return sched[-1][3]  # 越界按末段终温(与 monitor_agent 同口径,四轮对抗 N1)

_THERMO_COL_MAP = {'Step': 'step', 'Temp': 'temp', 'TotEng': 'etotal', 'PotEng': 'pe',
                   'KinEng': 'ke', 'Press': 'press', 'Volume': 'vol', 'Density': 'density'}


def parse_log_tail(log_path, n=40, log_format="lammps-thermo-8col"):
    """解析热力学日志尾部。优先表头自适应:在读取窗口内找最后一个 'Step Temp ...' 表头行,
    按列名映射(列序无关,兼容 cpcm 的 PotEng/KinEng 与 Density/Volume 换序);
    窗口内无表头时按 log_format 位置兜底:
    lammps-thermo-8col: Step Temp TotEng PotEng KinEng Press Volume Density
    lammps-thermo-7col: Step Temp TotEng PotEng KinEng Press Volume(board_feed 转换格式,
      无 Density 列;board_feed.py 已被 agent 自行删除,列序按"8col 去末尾 Density"推断)"""
    if not log_path or not os.path.exists(log_path):
        return []
    try:
        with open(log_path, 'rb') as f:
            f.seek(0, 2); size = f.tell()
            buf = b''
            # 读够 n+5 行后继续往回读找热力学表头(列序自适应);
            # 上限 3000 行:已完成的作业日志尾部有长收尾段,表头可能在数百行之前
            while size > 0:
                chunk = min(4096, size)
                f.seek(size - chunk); buf = f.read(chunk) + buf; size -= chunk
                nl = buf.count(b'\n')
                if nl > 3000 or (nl > n + 5 and b'Step' in buf and
                                 re.search(rb'^\s*Step\s+Temp', buf, re.M)):
                    break
            lines = buf.decode('utf-8', errors='ignore').split('\n')
            # 表头自适应·分段映射:每遇到热力学表头就更新列映射,其后的数据行用该映射——
            # 重启续跑列序变更时,表头前后的行各用各的映射,不错列(2026-08-29 对抗审计 M1)
            col_idx = None  # 当前段的列名映射;窗口内从未见表头则按 log_format 位置兜底
            rows = []
            for line in lines:
                parts = line.strip().split()
                if len(parts) >= 7 and parts[0] == 'Step' and 'Temp' in parts:
                    col_idx = {i: _THERMO_COL_MAP[p] for i, p in enumerate(parts)
                               if p in _THERMO_COL_MAP}
                    continue
                if not parts or not parts[0].isdigit():
                    continue
                try:
                    if col_idx:
                        if len(parts) <= max(col_idx):
                            continue
                        row = {k: (int(parts[i]) if k == 'step' else float(parts[i]))
                               for i, k in col_idx.items()}
                        row.setdefault('density', 0.0)
                        rows.append(row)
                    elif log_format == "lammps-thermo-7col" and len(parts) >= 7:
                        rows.append({'step': int(parts[0]), 'temp': float(parts[1]),
                                     'etotal': float(parts[2]), 'pe': float(parts[3]),
                                     'ke': float(parts[4]), 'press': float(parts[5]),
                                     'vol': float(parts[6]), 'density': 0.0})
                    elif log_format == "lammps-thermo-8col" and len(parts) >= 8:
                        rows.append({'step': int(parts[0]), 'temp': float(parts[1]),
                                     'etotal': float(parts[2]), 'pe': float(parts[3]),
                                     'ke': float(parts[4]), 'press': float(parts[5]),
                                     'vol': float(parts[6]), 'density': float(parts[7])})
                except (ValueError, IndexError):
                    pass
            # nan/inf 防护:跑飞的日志会带非法浮点,进 JSON 响应会击穿前端 JSON.parse
            rows = [r for r in rows
                    if all(math.isfinite(v) for v in r.values() if isinstance(v, float))]
            return rows[-n:]
    except Exception:
        return []

def parse_species(species_path):
    """解析 ReaxFF species 文件，返回最新一帧的物种统计。"""
    if not species_path or not os.path.exists(species_path):
        return {}
    try:
        with open(species_path, 'r', errors='ignore') as f:
            lines = f.readlines()
        if not lines:
            return {}
        last_header = None
        last_data = None
        for i, line in enumerate(lines):
            if line.strip().startswith('#'):
                last_header = line.strip()
                if i + 1 < len(lines):
                    last_data = lines[i + 1].strip()
        if not last_header or not last_data:
            return {}
        header_parts = last_header.lstrip('#').strip().split()
        data_parts = last_data.split()
        if len(header_parts) != len(data_parts):
            return {}
        result = {}
        for h, d in zip(header_parts, data_parts):
            try:
                result[h] = int(d)
            except Exception:
                try:
                    result[h] = float(d)
                except Exception:
                    result[h] = d
        species_counts = {}
        for k, v in result.items():
            if k not in ('Timestep', 'No_Moles', 'No_Specs') and isinstance(v, int):
                species_counts[k] = v
        top_species = sorted(species_counts.items(), key=lambda x: x[1], reverse=True)[:15]
        return {
            'timestep': result.get('Timestep', 0),
            'no_moles': result.get('No_Moles', 0),
            'no_specs': result.get('No_Specs', 0),
            'top_species': [{'name': k, 'count': v} for k, v in top_species],
        }
    except Exception as e:
        return {'error': str(e)}

def parse_atom_count(log_path):
    """从日志开头解析实际运行原子数（如 'with 2576 atoms'）"""
    if not log_path or not os.path.exists(log_path):
        return 0
    try:
        with open(log_path, 'rb') as f:
            # 只读前 8192 字节找原子数
            buf = f.read(8192).decode('utf-8', errors='ignore')
        # 优先匹配 Loop time 行中的 with X atoms
        m = re.search(r'with\s+(\d+)\s+atoms', buf)
        if m:
            return int(m.group(1))
        # 回退到 reading atoms ...\n  X atoms
        m = re.search(r'reading atoms\s*\.\.\.\s*\n\s*(\d+)\s+atoms', buf)
        if m:
            return int(m.group(1))
    except Exception:
        pass
    return 0

def _pids_from_pidfile(prod_dir):
    """任务目录下 .pids 文件登记的外部启动 lmp 进程(仍校验进程真实存活且为 lmp_mpi)"""
    pids = []
    aux = os.path.join(prod_dir, ".pids") if prod_dir else None
    if aux and os.path.exists(aux):
        try:
            with open(aux) as f:
                for tok in f.read().split():
                    if tok.isdigit() and os.path.exists("/proc/%s" % tok):
                        try:
                            with open("/proc/%s/cmdline" % tok, 'rb') as cf:
                                if b"lmp_mpi" in cf.read():
                                    pids.append(int(tok))
                        except (PermissionError, FileNotFoundError, OSError):
                            pass
        except Exception:
            pass
    return pids


# /proc 单趟扫描缓存:一次遍历同时产出 cwd→pids 映射和 blind 列表。
# 此前 get_lmp_pids 对每个注册条目全扫一遍 /proc(scan_tasks 一次请求
# = 条目数 × 全机 PID 数 次 read),看板 3s 一刷直接把 CPU 烧到 60%+。
_PROC_SCAN_CACHE = {'ts': 0.0, 'by_cwd': {}, 'blind': []}


def _proc_lmp_scan():
    now = time.time()
    c = _PROC_SCAN_CACHE
    if now - c['ts'] < 2.0:
        return c
    by_cwd, blind = {}, []
    try:
        for pid_dir in os.listdir("/proc"):
            if not pid_dir.isdigit():
                continue
            try:
                with open(f"/proc/{pid_dir}/cmdline", 'rb') as f:
                    cmdline = f.read().replace(b'\x00', b' ').decode('utf-8', errors='ignore')
                # 2026-10-08: 本机 lmp 二进制名是 lmp 而非 lmp_mpi (PAM_main 手工发车),
                # 词边界匹配防误伤 (如 "clump"/"lmpX")
                if not re.search(r'(^|[/\s])lmp(_mpi)?\s', cmdline):
                    continue
                try:
                    cwd = os.readlink(f"/proc/{pid_dir}/cwd")
                except PermissionError:
                    blind.append(int(pid_dir))
                    continue
                by_cwd.setdefault(os.path.abspath(cwd), []).append(int(pid_dir))
            except (PermissionError, FileNotFoundError, OSError):
                pass
    except Exception:
        pass
    c['ts'] = now
    c['by_cwd'] = by_cwd
    c['blind'] = blind
    return c


def get_lmp_pids(prod_dir):
    pids = []
    if not prod_dir:
        return pids
    target = os.path.abspath(prod_dir)
    pids.extend(_proc_lmp_scan()['by_cwd'].get(target, []))
    # 附加回退: 任务目录下 .pids 文件登记的外部启动 lmp 进程
    # (用于 cwd 不在 RUN_CASE_BASE 扫描树内的手工/复现任务)
    pids.extend(_pids_from_pidfile(prod_dir))
    return pids


# mdorch 服务态发车的 lmp 进程对 kkk 的 /proc/PID/cwd 不可读(ptrace 限制),
# cwd 匹配法对这些进程全盲 —— 记录 cwd 不可读但 cmdline 命中的进程作归属候选
def blind_lmp_pids():
    return list(_proc_lmp_scan()['blind'])


# 判活兜底缓存: {prod_dir: [last_step, last_change_ts]}。cwd 扫描为盲时,
# 看 step 是否还在变(真相源是日志本身,不经过任何模型)。thermo 每 ~2.5min
# 才落一行,而看板 3s 一刷,单看"两次 poll 间推进"只会亮一个周期——改记
# 「step 最近一次变化时刻」,15 分钟内动过即认活(6 个 thermo 间隔无变化=死)
_LIVENESS_CACHE = {}


def _liveness_step_fallback(key, step, pids):
    """cwd 匹配为盲(mdorch 属主)时按日志 step 变化判活;返回 (alive, pids)。"""
    now = time.time()
    if pids:
        _LIVENESS_CACHE[key] = [step, now]
        return True, pids
    ent = _LIVENESS_CACHE.get(key)
    if ent is None:
        # 首见不宽限:变化时刻记 0。否则重启后 15 分钟内全部死案误亮
        # (2026-09-15 实测 48/48 全绿)。真跑最迟一个 thermo 间隔内 step
        # 变化即转活,代价只是监控重启后 ≤2.5min 的保守红灯。
        _LIVENESS_CACHE[key] = [step, 0]
        return False, pids
    if step != ent[0]:
        ent[0] = step
        ent[1] = now
    if ent[1] and now - ent[1] < 900:
        return True, blind_lmp_pids()
    return False, pids


def pids_for_entry(entry):
    """按 registry 条目的 pid_source 分派判活:hpc 条目永不走 /proc。"""
    src = entry.get("pid_source", "proc-cwd")
    prod = entry.get("prod_dir")
    if src == "proc-cwd":
        found = get_lmp_pids(prod)
        if found:
            return found
        # 2026-09-12 修复: 权限墙下 mdorch 进程的 /proc/<pid>/cwd 对 kkk
        # Permission denied(扫描全盲, S2 曾被误判已停止)。回退: 用 launch_agent
        # 登记的 pids + cmdline 校验(cmdline 跨 uid 可读)判活。
        out = []
        for p in entry.get("pids") or []:
            try:
                p = int(p)
            except (TypeError, ValueError):
                continue
            try:
                with open("/proc/%d/cmdline" % p, 'rb') as cf:
                    if b"lmp_mpi" in cf.read():
                        out.append(p)
            except (PermissionError, FileNotFoundError, OSError):
                pass
        return out
    if src == "pids-file":
        return _pids_from_pidfile(prod)
    if src == "registered":
        out = []
        for p in entry.get("pids") or []:
            try:
                p = int(p)
            except (TypeError, ValueError):
                continue
            # pid 复用防御:光 /proc 存在不够,cmdline 必须仍是 lmp_mpi
            try:
                with open("/proc/%d/cmdline" % p, 'rb') as cf:
                    if b"lmp_mpi" in cf.read():
                        out.append(p)
            except (PermissionError, FileNotFoundError, OSError):
                pass
        return out
    return []


# ── GROMACS 运行扫描(2026-09-10):唯一实现已抽到 gmx_scan.py(与 MCP 工具
# sim_gmx_status 共享);此处 re-export 保持既有调用面不变。 ──
from gmx_scan import (  # noqa: E402,F401
    _GMX_STAGE_LOGS, _gmx_total_steps, get_gmx_pids, gmx_run_detail,
    parse_gmx_log, scan_gromacs_runs)
from gmx_scan import monitor_roots as _monitor_roots  # noqa: E402,F401

def parse_orchestrator_log(n=30):
    log_path = os.path.join(BASE, "logs", "orchestrator_v3.3.jsonl")
    if not os.path.exists(log_path):
        return []
    try:
        with open(log_path, 'rb') as f:
            f.seek(0, 2)
            size = f.tell()
            buf = b''
            while size > 0 and len(buf.split(b'\n')) <= n + 5:
                chunk = min(8192, size)
                f.seek(size - chunk)
                buf = f.read(chunk) + buf
                size -= chunk
            lines = buf.decode('utf-8', errors='ignore').strip().split('\n')
            logs = []
            for line in lines[-n:]:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    logs.append({
                        'time': entry.get('ts', ''),
                        'level': entry.get('level', 'INFO'),
                        'msg': entry.get('msg', '')
                    })
                except (json.JSONDecodeError, Exception):
                    pass
            return logs
    except Exception:
        return []

def parse_strategy_log(n=20):
    log_path = os.path.join(BASE, "logs", "strategy_decisions.jsonl")
    if not os.path.exists(log_path):
        return []
    try:
        with open(log_path, 'rb') as f:
            f.seek(0, 2)
            size = f.tell()
            buf = b''
            while size > 0 and len(buf.split(b'\n')) <= n + 5:
                chunk = min(8192, size)
                f.seek(size - chunk)
                buf = f.read(chunk) + buf
                size -= chunk
            lines = buf.decode('utf-8', errors='ignore').strip().split('\n')
            logs = []
            for line in lines[-n:]:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    logs.append({
                        'time': entry.get('ts', ''),
                        'phase_from': entry.get('phase_from', ''),
                        'phase_to': entry.get('phase_to', ''),
                        'trigger': entry.get('trigger', ''),
                        'decision': entry.get('decision', ''),
                        'details': entry.get('details', {})
                    })
                except (json.JSONDecodeError, Exception):
                    pass
            return logs
    except Exception:
        return []

def _parse_any_ts(v):
    """epoch 秒(float/int/数字串)或 ISO 'YYYY-MM-DDTHH:MM:SS[.ffffff]' → epoch;失败 None。"""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v or '').strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    for fmt in ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S'):
        try:
            return time.mktime(time.strptime(s, fmt))
        except Exception:
            continue
    return None


def _scan_jsonl_tail(path, max_bytes=2 * 1024 * 1024):
    """读 jsonl 尾部 ≤max_bytes 逐行容错解析(截断点首行可能是半行,丢弃);
    缺文件/坏行返回已解析部分,永不抛。"""
    rows = []
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                f.readline()
            data = f.read().decode('utf-8', errors='replace')
    except Exception:
        return rows
    for line in data.split('\n'):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _friction_ts(row):
    """friction.jsonl 的 t 是毫秒时间戳;坏值返回 None。"""
    try:
        return float(row.get('t')) / 1000.0
    except (TypeError, ValueError):
        return None


def build_trajectory(task=None, session=None, limit=300):
    """每任务/每会话轨迹时间线(2026-09-09 经验沉淀看板面)。
    任务轨迹 = pipeline 事件流(按 case_id)+ orchestrator 日志(消息含 case_id)
              + 策略决策(整行含 case_id);会话轨迹 = friction.jsonl 轮级行。
    只读组合既有日志,一个源缺席不影响其它源,缺文件/坏行降级为空。"""
    items = []
    if task:
        for ev in _scan_jsonl_tail(paths.pipeline_events_log()):
            if str(ev.get('case_id') or '') != task:
                continue
            items.append({
                'ts': _parse_any_ts(ev.get('ts')),
                'time': str(ev.get('ts') or ''),
                'src': 'pipeline',
                'text': '%s %s' % (ev.get('status', ''),
                                   str(ev.get('error') or ev.get('reason') or '')),
                'extra': {k: ev.get(k) for k in ('status', 'step', 'risk_score', 'verdict')
                          if ev.get(k) is not None},
            })
        for line in _scan_jsonl_tail(os.path.join(BASE, 'logs', 'orchestrator_v3.3.jsonl')):
            msg = str(line.get('msg') or '')
            if task not in msg:
                continue
            items.append({'ts': _parse_any_ts(line.get('ts')),
                          'time': str(line.get('ts') or ''),
                          'src': 'orchestrator',
                          'text': '[%s] %s' % (line.get('level', 'INFO'), msg)})
        for line in _scan_jsonl_tail(os.path.join(BASE, 'logs', 'strategy_decisions.jsonl')):
            if task not in json.dumps(line, ensure_ascii=False):
                continue
            items.append({'ts': _parse_any_ts(line.get('ts')),
                          'time': str(line.get('ts') or ''),
                          'src': 'strategy',
                          'text': '%s→%s %s %s' % (line.get('phase_from', '?'),
                                                   line.get('phase_to', '?'),
                                                   line.get('trigger', ''),
                                                   line.get('decision', ''))})
    if session:
        for row in _scan_jsonl_tail(paths.friction_log()):
            if row.get('kind') != 'turn-friction' or str(row.get('session') or '') != session:
                continue
            t = _friction_ts(row)
            items.append({
                'ts': t,
                'time': time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(t)) if t else '',
                'src': 'friction',
                'text': 'turn %s %s interrupt=%s err=%s deny=%s retry=%s tools=%s' % (
                    row.get('turn'), row.get('reason', '?'),
                    row.get('interrupts', 0), row.get('tool_errors', 0),
                    row.get('denials', 0), row.get('retries', 0), row.get('tools', 0)),
                'extra': {'failed_tools': row.get('failed_tools') or []},
            })
    items.sort(key=lambda it: (it['ts'] is None, it['ts'] or 0))
    items = items[-limit:]

    # 会话摩擦总览:friction.jsonl 按 session 聚合(无参调用时的入口面板)
    sessions = {}
    for row in _scan_jsonl_tail(paths.friction_log()):
        if row.get('kind') != 'turn-friction':
            continue
        sid = str(row.get('session') or '')
        if not sid:
            continue
        agg = sessions.setdefault(sid, {'session': sid, 'turns': 0, 'interrupts': 0,
                                        'tool_errors': 0, 'denials': 0, 'retries': 0,
                                        'first': None, 'last': None})
        agg['turns'] += 1
        for k in ('interrupts', 'tool_errors', 'denials', 'retries'):
            try:
                agg[k] += int(row.get(k) or 0)
            except (TypeError, ValueError):
                pass
        t = _friction_ts(row)
        if t is not None:
            agg['first'] = t if agg['first'] is None else min(agg['first'], t)
            agg['last'] = t if agg['last'] is None else max(agg['last'], t)
    overview = sorted(sessions.values(),
                      key=lambda a: (a['last'] or 0), reverse=True)[:50]

    return {'task': task or '', 'session': session or '',
            'items': items, 'sessions': overview, 'ts': time.time()}


# ===== 轨迹三维视图(2026-10-05): OVITO 式实时观看 lammpstrj =====
# 三路由: /api/traj_cases(清单) /api/traj_index(帧偏移索引,增量续扫) /api/traj_frame(按需单帧)
# 只读;路径走 realpath 前缀闸,与演化门 _contained 同纪律。
TRAJ_CASES_ROOT = os.path.join(paths.data_root(), 'cases')

# 原子量→元素(最近邻,容差 0.05):覆盖 MD 常见元素;认不出的前端标 T<n>
_MASS_ELEM = [
    (1.008, 'H'), (4.003, 'He'), (6.941, 'Li'), (9.012, 'Be'), (10.811, 'B'),
    (12.011, 'C'), (14.007, 'N'), (15.999, 'O'), (18.998, 'F'), (20.180, 'Ne'),
    (22.990, 'Na'), (24.305, 'Mg'), (26.982, 'Al'), (28.086, 'Si'), (30.974, 'P'),
    (32.065, 'S'), (35.453, 'Cl'), (39.948, 'Ar'), (39.098, 'K'), (40.078, 'Ca'),
    (47.867, 'Ti'), (50.942, 'V'), (51.996, 'Cr'), (54.938, 'Mn'), (55.845, 'Fe'),
    (58.693, 'Ni'), (63.546, 'Cu'), (65.380, 'Zn'), (69.723, 'Ga'), (72.630, 'Ge'),
    (74.922, 'As'), (78.971, 'Se'), (79.904, 'Br'), (85.468, 'Rb'), (87.620, 'Sr'),
    (107.868, 'Ag'), (112.414, 'Cd'), (114.818, 'In'), (118.710, 'Sn'),
    (126.904, 'I'), (195.084, 'Pt'), (196.967, 'Au'), (200.592, 'Hg'), (207.200, 'Pb'),
]


def _traj_safe_path(case, fname):
    """case/file → 绝对路径;必须落在 cases 根内、.lammpstrj/.xyz 后缀、文件存在,否则 None"""
    if not case or not fname:
        return None
    if not fname.endswith(('.lammpstrj', '.xyz')) or '/' in fname or '\\' in fname:
        return None
    root = os.path.realpath(TRAJ_CASES_ROOT)
    p = os.path.realpath(os.path.join(root, case, fname))
    if p != root and p.startswith(root + os.sep) and os.path.isfile(p):
        return p
    return None


def _traj_scan_cases():
    """cases 树两层内找 *.lammpstrj,按 mtime 倒序(正在长的排最前)"""
    out = []
    root = TRAJ_CASES_ROOT
    if not os.path.isdir(root):
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        depth = 0 if rel == '.' else rel.count(os.sep) + 1
        if depth >= 2:
            dirnames[:] = []
        dirnames[:] = [d for d in dirnames if not d.startswith('.')]
        for fn in filenames:
            if not fn.endswith(('.lammpstrj', '.xyz')):
                continue
            try:
                st = os.stat(os.path.join(dirpath, fn))
            except OSError:
                continue
            out.append({'case': rel, 'file': fn, 'size': st.st_size,
                        'mtime': int(st.st_mtime)})
    out.sort(key=lambda e: -e['mtime'])
    return out[:200]


def _traj_type_elements(case_dir):
    """同目录第一个 *.data 的 Masses 段 → {type: 元素};无注释按原子量反推"""
    masses = {}
    try:
        names = sorted(os.listdir(case_dir))
    except OSError:
        return masses
    for fn in names:
        if not fn.endswith('.data'):
            continue
        try:
            with open(os.path.join(case_dir, fn), encoding='utf-8',
                      errors='replace') as f:
                in_m = False
                for line in f:
                    s = line.strip()
                    if s.startswith('Masses'):
                        in_m = True
                        continue
                    if in_m:
                        if not s:
                            if masses:
                                break
                            continue
                        m = re.match(r'^(\d+)\s+([0-9.]+)', s)
                        if not m:
                            break
                        masses[int(m.group(1))] = float(m.group(2))
                break
        except OSError:
            continue
    out = {}
    for t, mass in masses.items():
        elem = None
        for ref, sym in _MASS_ELEM:
            if abs(mass - ref) < 0.05:
                elem = sym
                break
        out[str(t)] = elem or ('T%d' % t)
    return out


_TRAJ_INDEX_CACHE = {}
_TRAJ_INDEX_LOCK = threading.Lock()


def _traj_index(fp):
    """帧偏移索引。缓存键 (size, mtime);文件只长不短时从上次位置增量续扫(实时性来源)。
    半帧(文件写到一半)不入索引,扫到的位置回退到该帧起点。"""
    if fp.endswith('.xyz'):
        return _xyz_index(fp)
    st = os.stat(fp)
    with _TRAJ_INDEX_LOCK:
        c = _TRAJ_INDEX_CACHE.get(fp)
        if c and c['size'] == st.st_size and c['mtime'] == st.st_mtime:
            return c
        if c and st.st_size > c['scanned'] and c['mtime'] <= st.st_mtime:
            start, frames = c['scanned'], list(c['frames'])
        else:
            start, frames = 0, []
        scanned = start
        with open(fp, 'rb') as f:
            f.seek(start)
            while True:
                off = f.tell()
                line = f.readline()
                if not line:
                    break
                if not line.startswith(b'ITEM: TIMESTEP'):
                    continue
                try:
                    t = int(float(f.readline()))
                    f.readline()  # ITEM: NUMBER OF ATOMS
                    n = int(f.readline())
                    f.readline()  # ITEM: BOX BOUNDS
                    for _ in range(3):
                        f.readline()
                    f.readline()  # ITEM: ATOMS ...
                    ok = True
                    for _ in range(n):
                        if not f.readline():
                            ok = False
                            break
                except (ValueError, EOFError):
                    ok = False
                if not ok:
                    scanned = off  # 半帧: 下次从该帧起点重扫
                    break
                frames.append({'t': t, 'offset': off, 'natoms': n})
                scanned = f.tell()
        c = {'size': st.st_size, 'mtime': st.st_mtime,
             'frames': frames, 'scanned': scanned}
        _TRAJ_INDEX_CACHE[fp] = c
        return c


def _xyz_index(fp):
    """xyz 多帧索引:帧= N 行+注释行+N 原子行。记录 sym→type 表与帧0包围盒(垫 10%)。
    增量续扫语义与 _traj_index 相同;半帧回退。"""
    st = os.stat(fp)
    with _TRAJ_INDEX_LOCK:
        c = _TRAJ_INDEX_CACHE.get(fp)
        if c and c['size'] == st.st_size and c['mtime'] == st.st_mtime:
            return c
        if c and st.st_size > c['scanned'] and c['mtime'] <= st.st_mtime:
            start, frames = c['scanned'], list(c['frames'])
            sym2t = dict(c.get('sym2type') or {})
            bbox = c.get('bbox')
        else:
            start, frames, sym2t, bbox = 0, [], {}, None
        scanned = start
        with open(fp, 'rb') as f:
            f.seek(start)
            while True:
                off = f.tell()
                line = f.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    n = int(line)
                except ValueError:
                    break  # 垃圾行:停(多半是半帧)
                f.readline()  # comment
                ok = True
                for _ in range(n):
                    al = f.readline()
                    if not al:
                        ok = False
                        break
                    if bbox is None or len(sym2t) < 64:
                        parts = al.split()
                        if len(parts) >= 4:
                            sym = parts[0].decode('utf-8', 'replace')
                            if sym not in sym2t:
                                sym2t[sym] = len(sym2t) + 1
                if not ok:
                    scanned = off
                    break
                frames.append({'t': len(frames), 'offset': off, 'natoms': n})
                scanned = f.tell()
                if bbox is None:
                    # 帧0 包围盒
                    f.seek(off)
                    f.readline()
                    f.readline()
                    lo = [1e30] * 3
                    hi = [-1e30] * 3
                    for _ in range(n):
                        p = f.readline().split()
                        if len(p) >= 4:
                            for d in range(3):
                                try:
                                    v = float(p[d + 1])
                                except ValueError:
                                    continue
                                lo[d] = min(lo[d], v)
                                hi[d] = max(hi[d], v)
                    if lo[0] <= hi[0]:
                        pad = max(1.0, 0.1 * max(hi[d] - lo[d] for d in range(3)))
                        bbox = [[lo[d] - pad, hi[d] + pad] for d in range(3)]
                    f.seek(scanned)
        c = {'size': st.st_size, 'mtime': st.st_mtime, 'frames': frames,
             'scanned': scanned, 'sym2type': sym2t, 'bbox': bbox,
             'fmt': 'xyz'}
        _TRAJ_INDEX_CACHE[fp] = c
        return c


def _xyz_frame(fp, idx, frames, meta):
    """读一帧 xyz:元素符号→type(sym2type),坐标原样;box 用索引里的帧0包围盒。"""
    fr = frames[idx]
    with open(fp, 'rb') as f:
        f.seek(fr['offset'])
        n = int(f.readline())
        f.readline()  # comment
        types, ids, xyz = [], [], []
        sym2t = meta.get('sym2type') or {}
        for i in range(n):
            parts = f.readline().split()
            if len(parts) < 4:
                break
            sym = parts[0].decode('utf-8', 'replace')
            types.append(sym2t.get(sym, 1))
            ids.append(i + 1)
            xyz.extend((float(parts[1]), float(parts[2]), float(parts[3])))
    box = meta.get('bbox') or [[0, 1], [0, 1], [0, 1]]
    return {'t': fr['t'], 'box': [list(b) for b in box], 'types': types,
            'xyz': xyz, 'ids': ids, 'natoms': len(types)}


def _traj_frame(fp, idx, frames):
    """按索引 seek 读一帧。认 ITEM: ATOMS 列序;xs/ys/zs 缩放坐标乘 box 还原真实坐标。
    三斜盒 v1 不解 tilt(按正交还原,第三列忽略)。.xyz 走 _xyz_frame。"""
    if fp.endswith('.xyz'):
        return _xyz_frame(fp, idx, frames, _traj_index(fp))
    fr = frames[idx]
    with open(fp, 'rb') as f:
        f.seek(fr['offset'])
        f.readline()  # ITEM: TIMESTEP
        t = int(float(f.readline()))
        f.readline()  # ITEM: NUMBER OF ATOMS
        n = int(f.readline())
        f.readline()  # ITEM: BOX BOUNDS ...
        box = []
        for _ in range(3):
            parts = f.readline().split()
            box.append([float(parts[0]), float(parts[1])])
        cols = f.readline().decode('utf-8', 'replace').split()[2:]
        want = None
        for cand in (('xs', 'ys', 'zs'), ('xsu', 'ysu', 'zsu'), ('x', 'y', 'z'),
                     ('xu', 'yu', 'zu')):
            if all(c in cols for c in cand):
                want = cand
                break
        if want is None:
            raise ValueError('无法识别的坐标列: %s' % ' '.join(cols))
        ix, iy, iz = cols.index(want[0]), cols.index(want[1]), cols.index(want[2])
        it = cols.index('type') if 'type' in cols else None
        iid = cols.index('id') if 'id' in cols else None
        iq = cols.index('q') if 'q' in cols else None
        scaled = want[0].startswith('xs')
        types = []
        ids = []
        xyz = []
        qs = []
        for _ in range(n):
            parts = f.readline().split()
            if not parts:
                break
            v = [float(parts[ix]), float(parts[iy]), float(parts[iz])]
            if scaled:
                v = [box[d][0] + v[d] * (box[d][1] - box[d][0]) for d in range(3)]
            xyz.extend(v)
            types.append(int(float(parts[it])) if it is not None else 1)
            ids.append(int(float(parts[iid])) if iid is not None else len(ids) + 1)
            if iq is not None:
                qs.append(float(parts[iq]))
    fr = {'t': t, 'box': box, 'types': types, 'xyz': xyz, 'ids': ids,
          'natoms': len(types)}
    if iq is not None and len(qs) == len(types):
        fr['q'] = qs
    return fr


# --- 键连(fix reaxff/bonds 输出):按 timestep 建偏移索引,与 traj 帧精确匹配 ---
_BONDS_INDEX_CACHE = {}
_BO_CUT_RE = re.compile(rb'coarse bond order cutoff\s+([0-9.]+)')


def _bonds_index(fp):
    """bonds.reax → {timestep: offset}。增量续扫同 _traj_index;重复 timestep 后写赢
    (restart 重叠区以新数据为准)。顺带抓表头的程序设定键级阈值。"""
    st = os.stat(fp)
    with _TRAJ_INDEX_LOCK:
        c = _BONDS_INDEX_CACHE.get(fp)
        if c and c['size'] == st.st_size and c['mtime'] == st.st_mtime:
            return c
        if c and st.st_size > c['scanned'] and c['mtime'] <= st.st_mtime:
            start, tmap = c['scanned'], dict(c['tmap'])
            cutoff = c.get('cutoff')
        else:
            start, tmap, cutoff = 0, {}, None
        scanned = start
        with open(fp, 'rb') as f:
            f.seek(start)
            while True:
                off = f.tell()
                line = f.readline()
                if not line:
                    break
                if line.startswith(b'# Timestep'):
                    try:
                        tmap[int(line.split()[2])] = off
                    except (ValueError, IndexError):
                        pass
                elif cutoff is None and line.startswith(b'# Max number of bonds'):
                    m = _BO_CUT_RE.search(line)
                    if m:
                        cutoff = float(m.group(1))
                scanned = f.tell()
        c = {'size': st.st_size, 'mtime': st.st_mtime, 'tmap': tmap,
             'scanned': scanned, 'cutoff': cutoff}
        _BONDS_INDEX_CACHE[fp] = c
        return c


def _bonds_frame(fp, t, cutoff=0.3):
    """读 bonds.reax 里 timestep=t 的帧 → ([id_i, id_j, ...], [bo, ...])。
    行格式: id type nb id_1..id_nb mol bo_1..bo_nb abo nlp q。
    只收 bo>=cutoff 且 id<partner(去镜像重复)。"""
    idx = _bonds_index(fp)
    off = idx['tmap'].get(t)
    if off is None:
        # 精确匹配不上取最近 timestep(帧率不同的文件组合),差太远就算没有
        if not idx['tmap']:
            return [], [], None
        near = min(idx['tmap'], key=lambda k: abs(k - t))
        if abs(near - t) > 5000:
            return [], [], None
        off = idx['tmap'][near]
        t = near
    pairs, bos = [], []
    with open(fp, 'rb') as f:
        f.seek(off)
        n = None
        for line in f:
            if line.startswith(b'#'):
                if line.startswith(b'# Number of particles'):
                    try:
                        n = int(line.split()[-1])
                    except (ValueError, IndexError):
                        pass
                continue
            p = line.split()
            if len(p) < 4:
                continue
            try:
                aid, nb = int(p[0]), int(p[2])
            except ValueError:
                continue
            if len(p) < 4 + 2 * nb:
                continue  # 半行(写入中):跳过
            for k in range(nb):
                try:
                    bid = int(p[3 + k])
                    bo = float(p[4 + nb + k])
                except (ValueError, IndexError):
                    continue
                if bo >= cutoff and aid < bid:
                    pairs.extend((aid, bid))
                    bos.append(bo)
            if n is not None:
                n -= 1
                if n <= 0:
                    break
            elif not line.strip():
                break
    return pairs, bos, t


def _traj_bonds_file(case_dir):
    """同目录找键连文件:优先 bonds.reax,退而 *bonds*.reax"""
    try:
        names = os.listdir(case_dir)
    except OSError:
        return None
    if 'bonds.reax' in names:
        return os.path.join(case_dir, 'bonds.reax')
    for fn in sorted(names):
        if fn.endswith('.reax') and 'bond' in fn:
            return os.path.join(case_dir, fn)
    return None


# --- 距离判据在线算键(OVITO CreateBonds 思路):共价半径和×1.25,最小镜像,cell list ---
_COVALENT_RADII = {
    'H': 0.31, 'C': 0.76, 'N': 0.71, 'O': 0.66, 'F': 0.57, 'P': 1.07,
    'S': 1.05, 'Si': 1.11, 'Cl': 1.02, 'Fe': 1.24, 'Cu': 1.32, 'Al': 1.21,
    'Mg': 1.41, 'Na': 1.66, 'K': 2.03, 'Ca': 1.76, 'Li': 1.28, 'B': 0.84,
    'Ti': 1.60, 'Ni': 1.24, 'Zn': 1.22, 'Br': 1.20, 'I': 1.39,
}
_DIST_BOND_CACHE = {}
_OFF27 = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]


def _dist_bonds(key, fr, elements, scale=1.25):
    """按几何距离现算键表 → 行号对 [i,j,...](i<j)。cell list + 最小镜像;
    缓存按 (文件,帧号,size,mtime)。无键级信息,配位数着色与 reax 键共用。"""
    if key in _DIST_BOND_CACHE:
        return _DIST_BOND_CACHE[key]
    n, xyz, box = fr['natoms'], fr['xyz'], fr['box']
    L = [box[d][1] - box[d][0] for d in range(3)]
    rad = [_COVALENT_RADII.get(elements.get(str(t)), 1.0) for t in fr['types']]
    maxcut = 2 * (max(rad) if rad else 1.0) * scale
    cell = max(2.0, maxcut)
    nc = [max(1, int(L[d] // cell)) for d in range(3)]
    cw = [L[d] / nc[d] for d in range(3)]
    grid = {}
    for i in range(n):
        idx = tuple(int(((xyz[i * 3 + d] - box[d][0]) % L[d]) / cw[d]) % nc[d]
                    for d in range(3))
        grid.setdefault(idx, []).append(i)
    pairs = []
    for idx, atoms in grid.items():
        for o in _OFF27:
            nidx = ((idx[0] + o[0]) % nc[0], (idx[1] + o[1]) % nc[1],
                    (idx[2] + o[2]) % nc[2])
            for i in atoms:
                xi, yi, zi = xyz[i * 3], xyz[i * 3 + 1], xyz[i * 3 + 2]
                ri = rad[i]
                for j in grid.get(nidx, ()):
                    if j <= i:
                        continue
                    cut = (ri + rad[j]) * scale
                    dx = xyz[j * 3] - xi
                    dy = xyz[j * 3 + 1] - yi
                    dz = xyz[j * 3 + 2] - zi
                    dx -= round(dx / L[0]) * L[0]
                    dy -= round(dy / L[1]) * L[1]
                    dz -= round(dz / L[2]) * L[2]
                    if dx * dx + dy * dy + dz * dz <= cut * cut:
                        pairs.extend((i, j))
    if len(_DIST_BOND_CACHE) > 64:
        _DIST_BOND_CACHE.clear()
    _DIST_BOND_CACHE[key] = pairs
    return pairs


def _frame_bonds_rows(sp, i, idx, case_dir, src='auto', bo=None, dscale=None):
    """帧 + 键表(行号对):reax 文件优先(bo 缺省用程序表头阈值),无则距离判据。"""
    fr = _traj_frame(sp, i, idx['frames'])
    # xyz 无 id 契约(行序合成 id),reax 键表按 dump id 索引,不可套用 → 只用距离判据
    bf = _traj_bonds_file(case_dir) if src != 'dist' and idx.get('fmt') != 'xyz' else None
    if bf:
        if bo is None:
            bo = _bonds_index(bf).get('cutoff') or 0.3
        pairs, bos, bt = _bonds_frame(bf, fr['t'], bo)
        if pairs:
            # 原子 id → 帧内行号;查不到的(键表原子不在 dump 里)丢弃
            row = {}
            for ri, aid in enumerate(fr['ids']):
                row[aid] = ri
            bp, bb = [], []
            for k in range(0, len(pairs), 2):
                a, b = row.get(pairs[k]), row.get(pairs[k + 1])
                if a is not None and b is not None:
                    bp.extend((a, b))
                    bb.append(round(bos[k // 2], 3))
            if bp:
                fr['bonds'] = bp
                fr['bond_bo'] = bb
                fr['bonds_t'] = bt
                fr['bonds_src'] = 'reax'
    if 'bonds' not in fr and src != 'reax':
        sc = dscale or 1.25
        bp = _dist_bonds((sp, i, idx['size'], idx['mtime'], sc), fr,
                         _traj_type_elements(case_dir), sc)
        if bp:
            fr['bonds'] = bp
            fr['bonds_src'] = 'dist'
    return fr


# --- 反应产物:键图连通分量 → 分子式(Hill 序)计数。不解析 species.out ---
def _hill_formula(cnt):
    out = []

    def emit(e):
        out.append(e + (str(cnt[e]) if cnt[e] > 1 else ''))

    if 'C' in cnt:
        emit('C')
        if 'H' in cnt:
            emit('H')
        for e in sorted(cnt):
            if e not in ('C', 'H'):
                emit(e)
    else:
        for e in sorted(cnt):
            emit(e)
    return ''.join(out)


def _frame_species(fr, elements):
    """当前帧 top12 产物 [[分子式, 个数], ...];无键返回 None"""
    pairs = fr.get('bonds')
    if not pairs:
        return None
    n = fr['natoms']
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for k in range(0, len(pairs), 2):
        ra, rb = find(pairs[k]), find(pairs[k + 1])
        if ra != rb:
            parent[ra] = rb
    comp = {}
    for i in range(n):
        comp.setdefault(find(i), []).append(i)
    counts = {}
    for mem in comp.values():
        cnt = {}
        for i in mem:
            e = elements.get(str(fr['types'][i]), 'T%d' % fr['types'][i])
            cnt[e] = cnt.get(e, 0) + 1
        f = _hill_formula(cnt)
        counts[f] = counts.get(f, 0) + 1
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:12]
    return [[f, c] for f, c in top]


_SPECIES_SERIES_CACHE = {}


def _species_series(sp, idx, case_dir, cap=60):
    """产物演化序列:全轨迹均匀取 ≤cap 帧,每帧键图→分子式计数,top16 式对齐输出。
    按 (size,mtime) 缓存——traj_index 5s 轮询,不能每次重算。"""
    key = (sp, idx['size'], idx['mtime'])
    c = _SPECIES_SERIES_CACHE.get(key)
    if c is not None:
        return c
    nf = len(idx['frames'])
    if not nf:
        return None
    step = max(1, (nf + cap - 1) // cap)
    picks = list(range(0, nf, step))
    if picks[-1] != nf - 1:
        picks.append(nf - 1)
    elems = _traj_type_elements(case_dir)
    totals = {}
    per = []
    for i in picks:
        fr = _frame_bonds_rows(sp, i, idx, case_dir)
        sc = _frame_species(fr, elems) or []
        per.append((fr['t'], dict(sc)))
        for f, cc in sc:
            totals[f] = max(totals.get(f, 0), cc)
    top = [f for f, _ in sorted(totals.items(), key=lambda kv: -kv[1])[:16]]
    data = {'steps': [t for t, _ in per], 'names': top,
            'counts': {f: [d.get(f, 0) for _, d in per] for f in top}}
    if len(_SPECIES_SERIES_CACHE) > 32:
        _SPECIES_SERIES_CACHE.clear()
    _SPECIES_SERIES_CACHE[key] = data
    return data


# --- B 组分析:RDF / 键长键角分布 / MSD(帧级或文件级缓存) ---
_RDF_CACHE = {}


def _frame_rdf(key, fr, elements, pair=None, nbins=200, rmax=None):
    """帧级 RDF g(r):最小镜像 + cell list。pair=('C','O') 部分 RDF,None=全对。
    归一化对齐 OVITO CoordinationAnalysis:A≠B 时 hist·V/(N_A·N_B·4πr²dr),
    A==B(含全对)时 hist·2V/(N²·4πr²dr),每对只数一次。"""
    n, xyz, box = fr['natoms'], fr['xyz'], fr['box']
    L = [box[d][1] - box[d][0] for d in range(3)]
    if rmax is None:
        rmax = min(min(L) / 2, 10.0)
    else:
        rmax = max(0.5, min(rmax, min(L) / 2))  # 最小镜像下 rmax>min(L)/2 无意义且会拖垮邻居搜索
    ck = (key, pair, nbins, rmax)
    if ck in _RDF_CACHE:
        return _RDF_CACHE[ck]
    dr = rmax / nbins
    elems = [elements.get(str(t), 'T%d' % t) for t in fr['types']]
    if pair:
        sel_a = [i for i in range(n) if elems[i] == pair[0]]
        sel_b = [i for i in range(n) if elems[i] == pair[1]]
    else:
        sel_a = sel_b = list(range(n))
    na, nb = len(sel_a), len(sel_b)
    same = (pair is None) or (pair[0] == pair[1])
    cell = max(2.0, rmax)
    nc = [max(1, int(L[d] // cell)) for d in range(3)]
    cw = [L[d] / nc[d] for d in range(3)]
    grid = {}
    inset = [False] * n
    for i in sel_b:
        inset[i] = True
    for i in range(n):
        if not inset[i]:
            continue
        idx = tuple(int(((xyz[i * 3 + d] - box[d][0]) % L[d]) / cw[d]) % nc[d]
                    for d in range(3))
        grid.setdefault(idx, []).append(i)
    hist = [0] * nbins
    for i in sel_a:
        xi, yi, zi = xyz[i * 3], xyz[i * 3 + 1], xyz[i * 3 + 2]
        ci = tuple(int(((xyz[i * 3 + d] - box[d][0]) % L[d]) / cw[d]) % nc[d]
                   for d in range(3))
        for o in _OFF27:
            nidx = ((ci[0] + o[0]) % nc[0], (ci[1] + o[1]) % nc[1],
                    (ci[2] + o[2]) % nc[2])
            for j in grid.get(nidx, ()):
                if same and j <= i:
                    continue
                dx = xyz[j * 3] - xi
                dy = xyz[j * 3 + 1] - yi
                dz = xyz[j * 3 + 2] - zi
                dx -= round(dx / L[0]) * L[0]
                dy -= round(dy / L[1]) * L[1]
                dz -= round(dz / L[2]) * L[2]
                r2 = dx * dx + dy * dy + dz * dz
                if r2 < rmax * rmax:
                    b = int(math.sqrt(r2) / dr)
                    if b < nbins:
                        hist[b] += 1
    vol = L[0] * L[1] * L[2]
    g = []
    rs = []
    for b in range(nbins):
        r = (b + 0.5) * dr
        # OVITO 归一化用精确球壳体积 (4π/3)(r_hi³-r_lo³),非中心壳 4πr²dr
        r_lo, r_hi = b * dr, (b + 1) * dr
        shell = 4 * math.pi / 3 * (r_hi ** 3 - r_lo ** 3)
        if same:
            norm = (na * nb) * shell / (2.0 * vol)
        else:
            norm = (na * nb) * shell / vol
        g.append(hist[b] / norm if norm > 0 else 0.0)
        rs.append(r)
    out = {'r': rs, 'g': g, 'rmax': rmax, 'dr': dr,
           'pair': list(pair) if pair else None}
    if len(_RDF_CACHE) > 32:
        _RDF_CACHE.clear()
    _RDF_CACHE[ck] = out
    return out


_BHIST_CACHE = {}


def _frame_bond_hists(key, fr):
    """键长分布(bin 0.02Å,0–3Å)+ 键角分布(bin 2°,0–180°)。
    键角=键图中共享中心原子的两键夹角(最小镜像取向)。"""
    if key in _BHIST_CACHE:
        return _BHIST_CACHE[key]
    pairs = fr.get('bonds') or []
    n, xyz, box = fr['natoms'], fr['xyz'], fr['box']
    L = [box[d][1] - box[d][0] for d in range(3)]
    nlb = 150
    lh = [0] * nlb
    adj = [[] for _ in range(n)]
    for k in range(0, len(pairs), 2):
        a, b = pairs[k], pairs[k + 1]
        dx = xyz[b * 3] - xyz[a * 3]
        dy = xyz[b * 3 + 1] - xyz[a * 3 + 1]
        dz = xyz[b * 3 + 2] - xyz[a * 3 + 2]
        dx -= round(dx / L[0]) * L[0]
        dy -= round(dy / L[1]) * L[1]
        dz -= round(dz / L[2]) * L[2]
        r = math.sqrt(dx * dx + dy * dy + dz * dz)
        bi = int(r / 0.02)
        if 0 <= bi < nlb:
            lh[bi] += 1
        adj[a].append((b, (dx, dy, dz)))
        adj[b].append((a, (-dx, -dy, -dz)))
    nab = 90
    ah = [0] * nab
    for c in range(n):
        vs = adj[c]
        for u in range(len(vs)):
            for v in range(u + 1, len(vs)):
                va, vb = vs[u][1], vs[v][1]
                la = math.sqrt(va[0] ** 2 + va[1] ** 2 + va[2] ** 2)
                lb = math.sqrt(vb[0] ** 2 + vb[1] ** 2 + vb[2] ** 2)
                if la < 1e-9 or lb < 1e-9:
                    continue
                cosv = (va[0] * vb[0] + va[1] * vb[1] + va[2] * vb[2]) / (la * lb)
                cosv = max(-1.0, min(1.0, cosv))
                ang = math.degrees(math.acos(cosv))
                ah[min(nab - 1, int(ang / 2.0))] += 1
    out = {'len_x': [(i + 0.5) * 0.02 for i in range(nlb)], 'len_h': lh,
           'ang_x': [(i + 0.5) * 2.0 for i in range(nab)], 'ang_h': ah,
           'nbonds': len(pairs) // 2}
    if len(_BHIST_CACHE) > 64:
        _BHIST_CACHE.clear()
    _BHIST_CACHE[key] = out
    return out


_MSD_CACHE = {}
_UNWRAP_CACHE = {}


def _traj_unwrap(sp, idx):
    """全轨迹 unwrap:相邻帧最小镜像增量累加;restart 重复 t(非单调)整帧跳过。
    返回 {'ts':[...], 'frames':[{id:(x,y,z)}], 'fis':[原帧号...]};文件级缓存。"""
    key = (sp, idx['size'], idx['mtime'])
    if key in _UNWRAP_CACHE:
        return _UNWRAP_CACHE[key]
    frames = idx['frames']
    ts, out_frames, fis = [], [], []
    unwrap = None   # id -> [x,y,z] 去卷积坐标
    prev = None     # id -> [x,y,z] 原始坐标(上一帧)
    last_t = None
    for fi, meta in enumerate(frames):
        t = meta['t']
        if last_t is not None and t <= last_t:
            continue  # restart 重叠帧
        fr = _traj_frame(sp, fi, frames)
        L = [fr['box'][d][1] - fr['box'][d][0] for d in range(3)]
        cur = {}
        for i in range(fr['natoms']):
            cur[fr['ids'][i]] = (fr['xyz'][i * 3], fr['xyz'][i * 3 + 1],
                                 fr['xyz'][i * 3 + 2])
        if unwrap is None:
            unwrap = {a: list(p) for a, p in cur.items()}
        else:
            for a, p in cur.items():
                if a in prev and a in unwrap:
                    d = [p[k] - prev[a][k] for k in range(3)]
                    for k in range(3):
                        d[k] -= round(d[k] / L[k]) * L[k]
                    uw = unwrap[a]
                    uw[0] += d[0]
                    uw[1] += d[1]
                    uw[2] += d[2]
                elif a not in unwrap:
                    unwrap[a] = list(p)  # 新出现原子:以出现帧为参考
        ts.append(t)
        out_frames.append({a: tuple(unwrap[a]) for a in cur if a in unwrap})
        fis.append(fi)
        prev = cur
        last_t = t
    out = {'ts': ts, 'frames': out_frames, 'fis': fis}
    if len(_UNWRAP_CACHE) > 8:
        _UNWRAP_CACHE.clear()
    _UNWRAP_CACHE[key] = out
    return out


def _traj_msd(sp, idx):
    """全轨迹 MSD(相对帧 0,按原子 id 对齐),基于 _traj_unwrap。"""
    key = (sp, idx['size'], idx['mtime'])
    if key in _MSD_CACHE:
        return _MSD_CACHE[key]
    uw = _traj_unwrap(sp, idx)
    ref = uw['frames'][0] if uw['frames'] else {}
    ts, vals = [], []
    for t, pos in zip(uw['ts'], uw['frames']):
        s, cnt = 0.0, 0
        for a, p in pos.items():
            if a in ref:
                r = ref[a]
                s += ((p[0] - r[0]) ** 2 + (p[1] - r[1]) ** 2 +
                      (p[2] - r[2]) ** 2)
                cnt += 1
        ts.append(t)
        vals.append(s / cnt if cnt else 0.0)
    out = {'t': ts, 'msd': vals}
    if len(_MSD_CACHE) > 16:
        _MSD_CACHE.clear()
    _MSD_CACHE[key] = out
    return out


_CNA_CACHE = {}
# CNA 经典签名 → 结构 id(与 OVITO Structure Type 对齐):0 Other 1 FCC 2 HCP 3 BCC 4 ICO
_CNA_FCC = {(4, 2, 1): 12}
_CNA_HCP = {(4, 2, 1): 6, (4, 2, 2): 6}
_CNA_BCC = {(4, 4, 4): 6, (6, 6, 6): 8}
_CNA_ICO = {(5, 5, 5): 12}


def _cna_longest_chain(edges, nodes):
    """公共邻居键图的最长链 t(OVITO CNA 语义):最长简单路径边数;
    若路径两端间存在未用边(闭环),再 +1。图极小(≤6 点),DFS 穷举。
    只在 r≤6 且 s≤6 时调用——超出即不可能命中任何已知签名。"""
    adj = {v: [] for v in nodes}
    eset = set()
    for a, b in edges:
        adj[a].append(b)
        adj[b].append(a)
        eset.add((min(a, b), max(a, b)))
    best = 0

    def dfs(v, seen, d):
        nonlocal best
        if d > best:
            best = d
        for w in adj[v]:
            if w not in seen:
                seen.add(w)
                dfs(w, seen, d + 1)
                seen.discard(w)

    for v in nodes:
        dfs(v, {v}, 0)
    # 闭环:对每条边 (u,v),找避开该边的最长 u→v 路径,+1 即环长
    for u, v in eset:

        def dfs2(x, target, seen, d):
            if x == target:
                return d
            bd = -1
            for w in adj[x]:
                if w not in seen and (min(x, w), max(x, w)) != (u, v):
                    seen.add(w)
                    r = dfs2(w, target, seen, d + 1)
                    seen.discard(w)
                    if r > bd:
                        bd = r
            return bd

        cyc = dfs2(u, v, {u}, 0)
        if cyc >= 0 and cyc + 1 > best:
            best = cyc + 1
    return best


def _frame_cna(key, fr, cutoff=3.2):
    """固定截断 CNA(OVITO CNA FixedCutoff 语义):近邻对 (r,s,t) 签名 → FCC/HCP/BCC/ICO/Other。
    r=公共邻居数,s=公共邻居间键数,t=最长链。"""
    ck = (key, cutoff)
    if ck in _CNA_CACHE:
        return _CNA_CACHE[ck]
    n, xyz, box = fr['natoms'], fr['xyz'], fr['box']
    L = [box[d][1] - box[d][0] for d in range(3)]
    cell = max(2.0, cutoff)
    nc = [max(1, int(L[d] // cell)) for d in range(3)]
    cw = [L[d] / nc[d] for d in range(3)]
    grid = {}
    for i in range(n):
        idx = tuple(int(((xyz[i * 3 + d] - box[d][0]) % L[d]) / cw[d]) % nc[d]
                    for d in range(3))
        grid.setdefault(idx, []).append(i)
    nbr = [set() for _ in range(n)]
    cut2 = cutoff * cutoff
    for i in range(n):
        xi, yi, zi = xyz[i * 3], xyz[i * 3 + 1], xyz[i * 3 + 2]
        ci = tuple(int(((xyz[i * 3 + d] - box[d][0]) % L[d]) / cw[d]) % nc[d]
                   for d in range(3))
        for o in _OFF27:
            nidx = ((ci[0] + o[0]) % nc[0], (ci[1] + o[1]) % nc[1],
                    (ci[2] + o[2]) % nc[2])
            for j in grid.get(nidx, ()):
                if j <= i:
                    continue
                dx = xyz[j * 3] - xi
                dy = xyz[j * 3 + 1] - yi
                dz = xyz[j * 3 + 2] - zi
                dx -= round(dx / L[0]) * L[0]
                dy -= round(dy / L[1]) * L[1]
                dz -= round(dz / L[2]) * L[2]
                if dx * dx + dy * dy + dz * dz <= cut2:
                    nbr[i].add(j)
                    nbr[j].add(i)
    out = [0] * n
    t0 = time.time()
    for i in range(n):
        if (i & 63) == 0 and time.time() - t0 > 20:
            raise ValueError('CNA 计算超时(cutoff=%.2f 对该体系过大,请减小 cutoff)' % cutoff)
        ni = nbr[i]
        sig = {}
        for j in ni:
            common = ni & nbr[j]
            r = len(common)
            cl = list(common)
            edges = []
            for a in range(len(cl)):
                ca = cl[a]
                for b in range(a + 1, len(cl)):
                    if cl[b] in nbr[ca]:
                        edges.append((ca, cl[b]))
            s = len(edges)
            # r>6 或 s>6 不可能命中任何已知签名(421/422/444/555/666),跳过链计算
            t = _cna_longest_chain(edges, cl) if edges and r <= 6 and s <= 6 else 0
            sk = (r, s, t)
            sig[sk] = sig.get(sk, 0) + 1
        if sig == _CNA_FCC:
            out[i] = 1
        elif sig == _CNA_HCP:
            out[i] = 2
        elif sig == _CNA_BCC:
            out[i] = 3
        elif sig == _CNA_ICO:
            out[i] = 4
    counts = {'Other': 0, 'FCC': 0, 'HCP': 0, 'BCC': 0, 'ICO': 0}
    names = ['Other', 'FCC', 'HCP', 'BCC', 'ICO']
    for v in out:
        counts[names[v]] += 1
    res = {'cna': out, 'counts': counts, 'cutoff': cutoff}
    if len(_CNA_CACHE) > 32:
        _CNA_CACHE.clear()
    _CNA_CACHE[ck] = res
    return res


# --- 表达式选择(OVITO ExpressionSelect):AST 白名单求值,禁任意代码执行 ---
# 变量: id type element(字符串) x y z q coord(键数);运算: == != < <= > >= and or not 括号
import ast as _ast

_SEL_VARS = {'id', 'type', 'element', 'x', 'y', 'z', 'q', 'coord'}


def _sel_check(node):
    """白名单校验:只放 BoolOp/Compare/Name/Constant/UnaryOp(Not/USub)"""
    ok = (_ast.Expression, _ast.BoolOp, _ast.Compare, _ast.UnaryOp,
          _ast.Name, _ast.Load, _ast.Constant, _ast.And, _ast.Or, _ast.Not,
          _ast.USub, _ast.Eq, _ast.NotEq, _ast.Lt, _ast.LtE, _ast.Gt,
          _ast.GtE)
    if not isinstance(node, ok):
        raise ValueError('表达式含不允许的语法: %s' % type(node).__name__)
    if isinstance(node, _ast.Name) and node.id not in _SEL_VARS:
        raise ValueError('未知变量: %s(可用: %s)' % (node.id, ' '.join(sorted(_SEL_VARS))))
    for ch in _ast.iter_child_nodes(node):
        _sel_check(ch)


def _sel_eval(node, env):
    if isinstance(node, _ast.Expression):
        return _sel_eval(node.body, env)
    if isinstance(node, _ast.BoolOp):
        vals = [_sel_eval(v, env) for v in node.values]
        return all(vals) if isinstance(node.op, _ast.And) else any(vals)
    if isinstance(node, _ast.UnaryOp):
        v = _sel_eval(node.operand, env)
        return (not v) if isinstance(node.op, _ast.Not) else -v
    if isinstance(node, _ast.Name):
        return env[node.id]
    if isinstance(node, _ast.Constant):
        return node.value
    if isinstance(node, _ast.Compare):
        left = _sel_eval(node.left, env)
        for op, comp in zip(node.ops, node.comparators):
            right = _sel_eval(comp, env)
            if isinstance(op, _ast.Eq):
                ok = left == right
            elif isinstance(op, _ast.NotEq):
                ok = left != right
            elif isinstance(op, _ast.Lt):
                ok = left < right
            elif isinstance(op, _ast.LtE):
                ok = left <= right
            elif isinstance(op, _ast.Gt):
                ok = left > right
            else:
                ok = left >= right
            if not ok:
                return False
            left = right
        return True
    raise ValueError('表达式含不允许的语法')


def _traj_select(fr, elements, expr):
    """逐原子求值 → [0/1]*natoms。coord 用键图(有键时),q 无列时该变量恒 0"""
    tree = _ast.parse(expr, mode='eval')
    _sel_check(tree)
    n = fr['natoms']
    coord = [0] * n
    for k in range(0, len(fr.get('bonds') or []), 2):
        coord[fr['bonds'][k]] += 1
        coord[fr['bonds'][k + 1]] += 1
    qv = fr.get('q') or [0.0] * n
    xyz, ids, types = fr['xyz'], fr['ids'], fr['types']
    mask = []
    for i in range(n):
        env = {'id': ids[i], 'type': types[i],
               'element': elements.get(str(types[i]), 'T%d' % types[i]),
               'x': xyz[i * 3], 'y': xyz[i * 3 + 1], 'z': xyz[i * 3 + 2],
               'q': qv[i], 'coord': coord[i]}
        mask.append(1 if _sel_eval(tree, env) else 0)
    return mask


# --- 热力学量(log.lammps / *.stdout 的 Step 块):整文件解析,(size,mtime) 缓存 ---
_THERMO_CACHE = {}


def _thermo_parse(fp):
    """解析一个 LAMMPS 输出文件的 thermo 块 → {steps:[], cols:[], rows:{col:[...]}}。
    表头行为 'Step ...' 开头的列名行;数值行直到非数值行止。restart 重块按
    step 后写赢(与 bonds 索引同纪律)。"""
    steps_map = {}
    cols = None
    header = None
    try:
        with open(fp, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                s = line.strip()
                if s.startswith('Step ') or s == 'Step':
                    header = s.split()
                    cols = header
                    continue
                if header:
                    parts = s.split()
                    if len(parts) != len(header):
                        header = None
                        continue
                    try:
                        step = int(float(parts[0]))
                        vals = [float(x) for x in parts[1:]]
                    except ValueError:
                        header = None
                        continue
                    steps_map[step] = vals
    except OSError:
        return None
    if not steps_map or not cols:
        return None
    steps = sorted(steps_map)
    rows = {c: [steps_map[s][i] for s in steps] for i, c in enumerate(cols[1:])}
    return {'steps': steps, 'cols': cols[1:], 'rows': rows}


def _traj_thermo(case_dir):
    """case 目录的热力学序列:优先 log.lammps,空则回退 *.stdout;多源按 step 合并
    (log.lammps 优先,stdout 补缺)。"""
    try:
        names = os.listdir(case_dir)
    except OSError:
        return None
    cands = []
    if 'log.lammps' in names:
        cands.append(os.path.join(case_dir, 'log.lammps'))
    for fn in sorted(names):
        if fn.endswith('.stdout'):
            cands.append(os.path.join(case_dir, fn))
    merged = {}
    cols = None
    sig = []
    for fp in cands:
        try:
            st = os.stat(fp)
        except OSError:
            continue
        sig.append((fp, st.st_size, st.st_mtime))
    sig = tuple(sig)
    if _THERMO_CACHE.get(case_dir, {}).get('sig') == sig:
        return _THERMO_CACHE[case_dir]['data']
    for fp in cands:
        d = _thermo_parse(fp)
        if not d:
            continue
        if cols is None:
            cols = d['cols']
        elif d['cols'] != cols:
            continue  # 列集不同(不同 run 配置)不混排,防错位
        for i, s in enumerate(d['steps']):
            if s not in merged:
                merged[s] = [d['rows'][c][i] for c in d['cols']]
    if not merged:
        _THERMO_CACHE[case_dir] = {'sig': sig, 'data': None}
        return None
    steps = sorted(merged)
    data = {'steps': steps, 'cols': cols,
            'rows': {c: [merged[s][i] for s in steps]
                     for i, c in enumerate(cols)}}
    _THERMO_CACHE[case_dir] = {'sig': sig, 'data': data}
    return data


def _resolve_prod_dir(task_param):
    """按 case_id 找 prod_dir:先扫任务列表(目录名索引);查不到时兜底——
    adopt 接管的 case 目录名≠case_id,扫描列表永远查不到,state 里有真 prod_dir
    (24 轮看板白屏:查不到 → 404 → 前端 d.step 抛异常整屏留白)。"""
    all_tasks = scan_tasks()
    for group in ['active', 'today_stopped', 'history']:
        for t in all_tasks.get(group, []):
            if t['case_id'] == task_param:
                return t['prod_dir']
    st_task = (get_state().get('task') or {})
    if task_param == st_task.get('case_id') and st_task.get('prod_dir'):
        return st_task['prod_dir']
    return None


def get_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                state = json.load(f)
            # 2026-10-09 本机适配: 编排器 IDLE 时 state['task'] 为 null,
            # 下游大量 state.get('task', {}).get(...) 会 AttributeError, 统一归一化为 {}
            if isinstance(state, dict) and state.get('task') is None:
                state['task'] = {}
            return state
        except Exception:
            pass
    return {}

def scan_tasks():
    """扫描程序运行-case目录下的所有任务，按时间分组"""
    today = time.strftime('%Y%m%d')
    active = []
    today_stopped = []
    history = []
    if not os.path.exists(RUN_CASE_BASE):
        result = {"active": active, "today_stopped": today_stopped, "history": history,
                  "current_case_id": ""}
        _merge_registry(result, today, "")
        return result

    # 读取当前 orchestrator 管理的任务
    current_case_id = ""
    current_prod_dir = ""
    try:
        state = get_state()
        current_case_id = state.get("task", {}).get("case_id", "")
        current_prod_dir = state.get("task", {}).get("prod_dir", "") or ""
    except Exception:
        pass

    try:
        for date_dir in sorted(os.listdir(RUN_CASE_BASE), reverse=True):
            date_path = os.path.join(RUN_CASE_BASE, date_dir)
            if not os.path.isdir(date_path):
                continue
            for task_dir in sorted(os.listdir(date_path), reverse=True):
                task_path = os.path.join(date_path, task_dir)
                if not os.path.isdir(task_path):
                    continue
                # 查找活跃日志
                log_candidates = [
                    os.path.join(task_path, "production.stdout"),
                    os.path.join(task_path, "production_slow.stdout"),
                    os.path.join(task_path, "log.lammps"),
                    os.path.join(task_path, "log_production_slow.lammps"),
                    os.path.join(task_path, "production.log")
                ]
                active_log = None
                for lc in log_candidates:
                    if os.path.exists(lc) and os.path.getsize(lc) > 0:
                        active_log = lc
                        break
                if not active_log:
                    continue
                rows = parse_log_tail(active_log, 5)
                latest = rows[-1] if rows else {}
                pids = get_lmp_pids(task_path)
                _alive_now, pids = _liveness_step_fallback(task_path, latest.get('step', 0), pids)
                task = {
                    'case_id': task_dir,
                    'prod_dir': task_path,
                    'date': date_dir,
                    'step': latest.get('step', 0),
                    'temp': round(latest.get('temp', 0), 1),
                    'etotal': round(latest.get('etotal', 0), 1),
                    'alive': len(pids) > 0,
                    'pids_count': len(pids),
                    'completed': os.path.exists(os.path.join(task_path, 'final.data')),
                    'last_modified': time.strftime('%H:%M:%S', time.localtime(os.path.getmtime(active_log))),
                    # adopt 接管的 case:目录名≠case_id,按 state prod_dir 认亲
                    'is_current': (task_dir == current_case_id
                                   or (current_prod_dir and os.path.realpath(task_path) == os.path.realpath(current_prod_dir)))
                }
                if task['alive']:
                    active.append(task)
                elif date_dir == today:
                    today_stopped.append(task)
                else:
                    history.append(task)
    except Exception:
        pass
    # 编排器当前任务兜底:守护重启到 RUN_CASE_BASE 之外的目录(如 cases/ 树里的
    # T2000_rN)时目录扫描看不到,但 state.task.prod_dir 已被领养链更新——按它补一条
    if current_prod_dir and os.path.isdir(current_prod_dir):
        # FIX-DC(2026-09-18): recover 迁入 _rN 后 state 的 prod_dir 仍是 base,
        # 兜底条目读 base 残骸(run-0 step=160000)被列进"今日已停止"——真身在 _current。
        _cur = current_prod_dir + "_current"
        if os.path.islink(_cur) and os.path.isdir(os.path.realpath(_cur)):
            current_prod_dir = os.path.realpath(_cur)
        rp = os.path.realpath(current_prod_dir)
        listed = any(os.path.realpath(t.get('prod_dir') or '') == rp
                     for t in active + today_stopped + history)
        if not listed:
            cur_log = None
            for lc in (os.path.join(current_prod_dir, n) for n in
                       ("production.stdout", "production_slow.stdout", "log.lammps",
                        "log_production_slow.lammps", "production.log")):
                if os.path.exists(lc) and os.path.getsize(lc) > 0:
                    cur_log = lc
                    break
            if cur_log:
                rows = parse_log_tail(cur_log, 5)
                latest = rows[-1] if rows else {}
                pids = get_lmp_pids(current_prod_dir)
                _alive_now, pids = _liveness_step_fallback(current_prod_dir, latest.get('step', 0), pids)
                entry = {
                    'case_id': current_case_id or os.path.basename(current_prod_dir),
                    'prod_dir': current_prod_dir,
                    'date': today,
                    'step': latest.get('step', 0),
                    'temp': round(latest.get('temp', 0), 1),
                    'etotal': round(latest.get('etotal', 0), 1),
                    'alive': len(pids) > 0,
                    'pids_count': len(pids),
                    'completed': os.path.exists(os.path.join(current_prod_dir, 'final.data')),
                    'last_modified': time.strftime('%H:%M:%S', time.localtime(os.path.getmtime(cur_log))),
                    'is_current': True,
                }
                (active if entry['alive'] else today_stopped).append(entry)
    result = {"active": active, "today_stopped": today_stopped, "history": history,
              "current_case_id": current_case_id}
    _merge_registry(result, today, current_case_id)
    return result


def _registry_task_from_entry(entry, current_case_id):
    """registry 条目 → 看板任务 dict。本地条目按 pid_source 判活;
    hpc 条目读 hpc_cache(采集器落地),永不本地 /proc 探测。"""
    loc = entry.get("location") or {"type": "local"}
    if not isinstance(loc, dict):
        loc = {"type": "local"}
    fmt = entry.get("log_format", "lammps-thermo-8col")
    reg_at = str(entry.get("registered_at") or "")
    date = reg_at[:10].replace("-", "") if reg_at else time.strftime('%Y%m%d')
    task = {
        'case_id': entry.get("case_id", ""),
        'prod_dir': entry.get("prod_dir", ""),
        'date': date,
        'project': entry.get("project", "default"),
        'registered': True,
        'is_current': entry.get("case_id") == current_case_id,
    }
    if loc.get("type") == "hpc":
        # 缓存文件名与采集器同口径(清洗+hash 防碰撞,见 registry.hpc_cache_basename)
        cluster = loc.get("cluster") or "default"
        jobid = str(loc.get("jobid") or "")
        cache_base = os.path.join(paths.hpc_cache_dir(), registry.hpc_cache_basename(cluster, jobid))
        cache = {}
        try:
            with open(cache_base + ".json", encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            pass
        state = cache.get("state", "no-data")
        rows = parse_log_tail(cache_base + ".log_tail.txt", 5, fmt)
        latest = rows[-1] if rows else {}
        task.update({
            'remote': True, 'cluster': cluster, 'jobid': jobid,
            'scheduler_state': state,
            'step': latest.get('step', 0),
            'temp': round(latest.get('temp', 0), 1),
            'etotal': round(latest.get('etotal', 0), 1),
            'alive': state in ("running", "pending", "completing", "configuring"),
            'pids_count': 0,
            'last_modified': cache.get("collected_at", reg_at)[11:19] or reg_at,
        })
        return task
    _pd = entry["prod_dir"]
    _cur = _pd + "_current"  # FIX-DC: 跟随 recover 迁入指针(见 scan_tasks 兜底注释)
    if os.path.islink(_cur) and os.path.isdir(os.path.realpath(_cur)):
        _pd = os.path.realpath(_cur)
    log_path = os.path.join(_pd, entry["log_file"])
    rows = parse_log_tail(log_path, 5, fmt)
    latest = rows[-1] if rows else {}
    pids = pids_for_entry(entry)
    pids = _liveness_step_fallback(_pd, latest.get('step', 0), pids)[1]
    try:
        mtime = time.strftime('%H:%M:%S', time.localtime(os.path.getmtime(log_path)))
    except Exception:
        mtime = reg_at[11:19] or ""
    task.update({
        'remote': False,
        'step': latest.get('step', 0),
        'temp': round(latest.get('temp', 0), 1),
        'etotal': round(latest.get('etotal', 0), 1),
        'alive': len(pids) > 0,
        'pids_count': len(pids),
        'completed': os.path.exists(os.path.join(_pd, 'final.data')),
        'last_modified': mtime,
    })
    return task


def _merge_registry(result, today, current_case_id):
    """registry 优先:已登记但未被目录扫描覆盖的作业补入;按 prod_dir(本地)/case_id 去重。
    registry 损坏/为空时 load() 静默降级为空表,等价纯扫描模式。"""
    try:
        jobs = registry.load().get("jobs", [])
    except Exception:
        return
    if not jobs:
        return
    seen_dirs = set()
    seen_ids = set()
    seen_hpc = set()
    for group in ("active", "today_stopped", "history"):
        for t in result[group]:
            seen_ids.add(t.get("case_id"))
            if t.get("prod_dir"):
                seen_dirs.add(os.path.realpath(t["prod_dir"]))
    for entry in jobs:
        try:
            if not isinstance(entry, dict):
                continue  # 畸形条目跳过,不得拖垮整个 /api/tasks
            loc = entry.get("location") or {"type": "local"}
            if not isinstance(loc, dict):
                loc = {"type": "local"}
            if entry.get("case_id") in seen_ids:
                continue
            if loc.get("type") == "hpc":
                # hpc 条目无本地 prod_dir 去重键:同 cluster+jobid 的重复登记只许显示一次(三轮对抗)
                hpc_key = (str(loc.get("cluster") or "default"), str(loc.get("jobid") or ""))
                if hpc_key in seen_hpc:
                    continue
            elif entry.get("prod_dir") \
                    and os.path.realpath(entry["prod_dir"]) in seen_dirs:
                continue
            task = _registry_task_from_entry(entry, current_case_id)
        except Exception:
            continue
        # 采纳即回写 seen:registry 内部互异 case_id 但同 realpath 的条目也不许双双显示(二轮对抗)
        seen_ids.add(entry.get("case_id"))
        if loc.get("type") == "hpc":
            seen_hpc.add(hpc_key)
        elif entry.get("prod_dir"):
            seen_dirs.add(os.path.realpath(entry["prod_dir"]))
        if task['alive']:
            result["active"].append(task)
        elif task['date'] == today:
            result["today_stopped"].append(task)
        else:
            result["history"].append(task)

def get_orchestrator_pid():
    """扫描当前运行的 orchestrator 进程"""
    try:
        for pid_dir in os.listdir("/proc"):
            if not pid_dir.isdigit():
                continue
            try:
                with open(f"/proc/{pid_dir}/cmdline", 'rb') as f:
                    cmdline = f.read().replace(b'\x00', b' ').decode('utf-8', errors='ignore')
                if "orchestrator.py" in cmdline and "v3.3" in cmdline:
                    return int(pid_dir)
            except (PermissionError, FileNotFoundError, OSError):
                pass
    except Exception:
        pass
    return None

def get_monitor_daemon_health(daemon_pid, prod_dir):
    """检查 monitor daemon 的健康状态"""
    result = {"pid": daemon_pid, "alive": False, "last_write_sec": None, "healthy": False}
    if daemon_pid:
        result["alive"] = os.path.exists(f"/proc/{daemon_pid}")
    if prod_dir:
        live_file = os.path.join(prod_dir, ".monitor_live.json")
        if os.path.exists(live_file):
            result["last_write_sec"] = int(time.time() - os.path.getmtime(live_file))
            result["healthy"] = result["last_write_sec"] < 120  # 2 min threshold
    return result

def get_dsh_layer_status():
    """真实架构状态:dsh 裁决层(对话服务+审计通道) 与 监控通道(monitor_agent/定时巡检)。
    旧 orchestrator 进程已于 2026-06-30 停心跳,判断职责由 dsh 接管,看板改显此数据。"""
    import socket
    res = {
        'dsh_web_alive': False,
        'dsh_web_port': 3091,
        'last_audit_sec': None,
        'last_monitor_agent_sec': None,
        'push_cron': False,
        'orchestrator_note': '原 orchestrator 已于 2026-06-30 停心跳,判断职责由 dsh 裁决层接管',
    }
    try:
        s = socket.create_connection(('127.0.0.1', 3091), timeout=1)
        s.close()
        res['dsh_web_alive'] = True
    except Exception:
        pass
    audit = os.path.join(BASE, 'logs', 'claude_operations.jsonl')
    if os.path.exists(audit):
        now = time.time()
        res['last_audit_sec'] = int(now - os.path.getmtime(audit))
        try:
            from datetime import datetime
            last_ts = None
            with open(audit, encoding='utf-8', errors='replace') as f:
                for line in f:
                    if 'monitor_agent' in line:
                        try:
                            ts = json.loads(line).get('ts')
                            if ts:
                                last_ts = ts
                        except Exception:
                            pass
            if last_ts:
                s = str(last_ts)
                for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
                    try:
                        dt = datetime.strptime(s[:26], fmt)
                        res['last_monitor_agent_sec'] = int((datetime.now() - dt).total_seconds())
                        break
                    except ValueError:
                        continue
        except Exception:
            pass
    try:
        import subprocess
        out = subprocess.check_output(['crontab', '-l'], stderr=subprocess.DEVNULL, timeout=3).decode('utf-8', 'replace')
        res['push_cron'] = 'md_push_driver' in out
    except Exception:
        pass
    return res

def get_agent_chain(state):
    """构建 agent 执行链，展示每个子智能体的最近运行详情"""
    chain = []
    agent_names = {
        "preflight": "预检 Agent",
        "launch": "启动 Agent",
        "monitor": "监控 Agent",
        "recover": "修复 Agent",
        "preemptive_recover": "预防修复 Agent",
        "analyze": "分析 Agent"
    }
    agents = state.get("agents", {})
    for key, label in agent_names.items():
        data = agents.get(key, {})
        if not data:
            continue
        entry = {
            "name": key,
            "label": label,
            "status": data.get("status", data.get("success", "N/A")),
            "step": data.get("step", "N/A"),
            "error": data.get("error", ""),
            "details": {}
        }
        if key == "preflight":
            entry["details"]["issues"] = data.get("issues", [])
            entry["details"]["fixes"] = data.get("fixes_applied", [])
            entry["details"]["pass"] = data.get("pass", False)
        elif key == "launch":
            entry["details"]["pids"] = data.get("pids", [])
            entry["details"]["prod_dir"] = data.get("prod_dir", "")
        elif key in ("recover", "preemptive_recover"):
            entry["details"]["strategy"] = data.get("strategy", "")
            entry["details"]["strategy_name"] = data.get("strategy_name", "")
            entry["details"]["changes"] = data.get("changes", "")
            entry["details"]["root_cause"] = data.get("root_cause", "")
        elif key == "analyze":
            entry["details"]["char_yield"] = data.get("char_yield", 0)
            entry["details"]["p_retention"] = data.get("p_retention", 0)
        chain.append(entry)
    return chain

def get_status(prod_dir=None):
    state = get_state()
    monitor = state.get('agents', {}).get('monitor', {})
    phase = state.get('phase', 'UNKNOWN')
    analyze_result = state.get('agents', {}).get('analyze', {})

    # 动态读取当前任务工作区，实现 Agent 与 Case 分离
    if prod_dir is None:
        prod_dir = (state.get('task') or {}).get('prod_dir', _current_prod_dir())
    else:
        # FIX-PS(2026-09-18): 详情页查非当前任务时不能借用编排器当前相位
        # (T2500 在跑时 T2000 详情曾显示 MONITOR)——按本地产物推断
        _cur = (state.get('task') or {}).get('prod_dir') or ''
        try:
            _same = _cur and os.path.realpath(prod_dir) == os.path.realpath(_cur)
        except OSError:
            _same = False
        if not _same:
            phase = 'DONE' if os.path.exists(os.path.join(prod_dir, 'final.data')) else 'HISTORY'
            monitor = {}         # 非当前任务: state 里的 monitor/analyze 节是别人的
            analyze_result = {}  # 一律禁用, 只信本地产物与日志
    log_candidates = [
        os.path.join(prod_dir, "production.stdout"),
        os.path.join(prod_dir, "production_slow.stdout"),
        os.path.join(prod_dir, "log.lammps"),
        os.path.join(prod_dir, "log_production_slow.lammps"),
        os.path.join(prod_dir, "production.log")
    ]
    active_log = None
    for lc in log_candidates:
        if os.path.exists(lc) and os.path.getsize(lc) > 0:
            active_log = lc
            break

    rows = parse_log_tail(active_log, 40) if active_log else []
    latest = rows[-1] if rows else {}
    atom_count = parse_atom_count(active_log) if active_log else 0

    # 动力学阶段解析与总步数(配置温度程序末段结束步为总步数兜底,按项目生效)
    sched = _effective_schedule(prod_dir)
    sched_total = sched[-1][1] if sched else TOTAL_STEPS
    kinetic = current_kinetic_stage(prod_dir, latest.get('step', 0))
    stage_total = sum(n for _, n in parse_kinetic_stages(prod_dir))
    total_steps = stage_total if stage_total > 0 else sched_total
    # 领养案(无 Stage 注释/无温度程序, 如 equil): 以编排器 task.total_steps 为准,
    # 否则全局 SCHEDULE 兜底(1350000)会把进度算错(2026-09-19 equil 实测)
    _task_total = state.get('task', {}).get('total_steps')
    if stage_total <= 0 and _task_total and prod_dir == state.get('task', {}).get('prod_dir'):
        total_steps = _task_total

    # Completion override: ignore stale/overwritten log when finished
    if phase in ('DONE', 'FAILED'):
        step = max(sched_total, latest.get('step', 0) or 0)  # FIX-PS: 续跑目录的 sched_total 可能只是当段 run 值, 真步数取日志尾
        progress_pct = 100.0
        remaining_sec = 0
        alive = False
        pids = []
        speed = 0
        # Use last known monitor values if log is stale/overwritten
        temp = monitor.get('temp', latest.get('temp', 0.0))
        density = monitor.get('density', latest.get('density', 0.0))
    else:
        step = latest.get('step', 0)
        temp = latest.get('temp', 0.0)
        density = latest.get('density', 0.0)
        pids = get_lmp_pids(prod_dir)
        alive, pids = _liveness_step_fallback(prod_dir, step, pids)

        speed = 0
        remaining_sec = 0
        if len(rows) >= 2 and active_log:
            dt = rows[-1]['step'] - rows[0]['step']
            try:
                stat = os.stat(active_log)
                age = time.time() - stat.st_mtime
                speed = dt / max(age, 1) if age > 0 else 0
            except Exception:
                speed = 0
        if speed > 0 and step < total_steps:
            remaining_sec = (total_steps - step) / speed
        progress_pct = round(step / total_steps * 100, 1)
    
    # 物种分析
    species_file = state.get('task', {}).get('species_file', '')
    species_path = os.path.join(prod_dir, species_file) if species_file else None
    species_data = parse_species(species_path)

    # Agent 全链路状态
    agents = state.get('agents', {})
    agent_states = {}
    for name, data in agents.items():
        agent_states[name] = {
            'success': data.get('success', 'N/A') if isinstance(data, dict) else 'N/A',
            'status': data.get('status', 'N/A') if isinstance(data, dict) else 'N/A',
            'step': data.get('step', 'N/A') if isinstance(data, dict) else 'N/A',
            'error': data.get('error', '') if isinstance(data, dict) else '',
        }
    
    # 观测日志流（最近 monitor 的 anomalies）
    monitor_log = []
    for a in monitor.get('anomalies', []):
        monitor_log.append({
            'time': monitor.get('timestamp', ''),
            'type': a.get('type', ''),
            'severity': a.get('severity', ''),
            'message': a.get('message', '')
        })
    
    # 策略库状态
    db = {}
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE) as f:
                db = json.load(f)
        except Exception:
            pass
    
    # Token usage billing
    token_usage = {}
    token_path = os.path.join(BASE, '.token_usage.json')
    if os.path.exists(token_path):
        try:
            with open(token_path, 'r') as f:
                token_usage = json.load(f)
        except Exception:
            pass

    # Routine / Pipeline status
    routine_data = {}
    routine_path = os.path.join(BASE, '.routine_state.json')
    if os.path.exists(routine_path):
        try:
            with open(routine_path, 'r') as f:
                routine_data = json.load(f)
        except Exception:
            pass

    # Task Queue (upcoming tasks)
    task_queue = []
    queue_path = os.path.join(BASE, '.task_queue.json')
    if os.path.exists(queue_path):
        try:
            with open(queue_path, 'r') as f:
                q = json.load(f)
                task_queue = q.get('queue', [])
        except Exception:
            pass

    # Orchestrator & Daemon health
    orch_pid = get_orchestrator_pid()
    last_tick = state.get('last_tick')
    orch_healthy = False
    if last_tick:
        try:
            from datetime import datetime
            # Python 3.6 compatible parse (no fromisoformat)
            if '.' in last_tick:
                dt = datetime.strptime(last_tick, "%Y-%m-%dT%H:%M:%S.%f")
            else:
                dt = datetime.strptime(last_tick, "%Y-%m-%dT%H:%M:%S")
            orch_healthy = (datetime.now() - dt).total_seconds() < 120
        except Exception:
            pass
    daemon_pid = state.get('_monitor_daemon_pid')
    daemon_health = get_monitor_daemon_health(daemon_pid, prod_dir)
    agent_chain = get_agent_chain(state)

    return {
        'step': step,
        'atom_count': atom_count,
        'temp': round(temp, 1),
        'target_temp': round(target_temp(step, sched), 1),
        'density': round(density, 6),
        'etotal': round(latest.get('etotal', 0), 1),
        'pe': round(latest.get('pe', 0), 1),
        'ke': round(latest.get('ke', 0), 1),
        'press': round(latest.get('press', 0), 1),
        'vol': round(latest.get('vol', 0), 1),
        'phase': phase,
        'kinetic_stage': kinetic['stage'],
        'kinetic_stage_desc': kinetic['stage_desc'],
        'kinetic_stage_progress': kinetic['stage_progress'],
        'kinetic_stage_target': kinetic['stage_target'],
        'monitor_subphase': state.get('monitor_subphase', 'OBSERVE'),
        'monitor_subphase_history': state.get('monitor_subphase_history', [])[-20:],
        'monitor_status': monitor.get('status', 'UNKNOWN'),
        'risk_score': monitor.get('risk_score', 0),
        'anomalies_count': len(monitor.get('anomalies', [])),
        'trends': monitor.get('trends', {}),
        'alive': alive,
        'pids_count': len(pids),
        'monitor_daemon_pid': daemon_pid,
        'total_steps': total_steps,
        'progress_pct': progress_pct,
        'speed': round(speed, 1),
        'remaining_sec': int(remaining_sec),
        'char_yield': round(analyze_result.get('char_yield', 0), 2),
        'p_retention': round(analyze_result.get('p_retention', 0), 2),
        'history': [{'step': r['step'], 'temp': r['temp'], 'etotal': r['etotal'],
                     'pe': r['pe'], 'ke': r.get('ke', 0), 'vol': r['vol'], 'press': r['press']} for r in rows],
        'timestamp': time.strftime('%H:%M:%S'),
        'agents': agent_states,
        'monitor_log': monitor_log,
        'recovery_history': state.get('recovery_history', []),
        'strategy_db': db.get('strategies', {}),
        'system_log': parse_orchestrator_log(30),
        'strategy_log': parse_strategy_log(20),
        'task': {
            'case_id': state.get('task', {}).get('case_id', ''),
            'prod_dir': state.get('task', {}).get('prod_dir', ''),
            'data_file': state.get('task', {}).get('data_file', ''),
            'ff_file': state.get('task', {}).get('ff_file', ''),
            'cores': state.get('task', {}).get('cores', 0),
            'species_file': state.get('task', {}).get('species_file', ''),
        },
        'species': species_data,
        'token_usage': token_usage,
        'routine': routine_data,
        'task_queue': task_queue,
        # New agent runtime fields
        'orchestrator_pid': orch_pid,
        'orchestrator_last_tick': last_tick,
        'orchestrator_healthy': orch_healthy,
        'monitor_daemon_healthy': daemon_health.get('healthy', False),
        'monitor_daemon_alive': daemon_health.get('alive', False),
        'monitor_daemon_last_write_sec': daemon_health.get('last_write_sec'),
        'agent_chain': agent_chain,
        'dsh_layer': get_dsh_layer_status(),
    }

# dsh 自动审批开关文件(dsh-md-auto-approve 插件每次审批请求时读它;随 DSH_HOME 外置)
AUTO_APPROVE_FLAG = os.path.join(paths.dsh_home(make=False), 'auto-approve.json')

# goal 轮间隔(2026-09-26): dsh-goal-throttle 插件每轮实时读取; 看板控件读写
GOAL_INTERVAL_FILE = os.path.expanduser('~/.dsh-goal-interval')  # 2026-10-08 本机适配: dsh 以 server 身份运行,插件读 ~/.dsh-goal-interval

def _read_goal_interval():
    try:
        v = int(open(GOAL_INTERVAL_FILE).read().strip())
        return v if v >= 0 else None
    except Exception:
        return None

def _write_goal_interval(ms):
    ms = int(ms)
    if ms < 0 or ms > 30 * 24 * 3600 * 1000:
        raise ValueError('ms 需在 0 ~ 30天 之间')
    with open(GOAL_INTERVAL_FILE, 'w') as f:
        f.write(str(ms))
    try:
        os.chmod(GOAL_INTERVAL_FILE, 0o666)
    except OSError:
        pass
    return ms

# 人工闸销项收件箱(2026-09-14): 看板只追加请求行, 编排器 tick 经
# user_gates.sweep_requests 单写者落账——看板无 gates 文件直写权, 审计链不破
GATE_INBOX = os.path.join(paths.data_root(), '..', '..',
                          'agent_deploy_kit_20260630', 'logs', 'user_gate_requests.jsonl')

def _append_gate_resolve(ref, by, note=''):
    line = json.dumps({'op': 'resolve', 'ref': str(ref)[:160],
                       'by': str(by or 'dashboard-user')[:120],
                       'note': str(note)[:200]}, ensure_ascii=False)
    with open(GATE_INBOX, 'a', encoding='utf-8') as f:
        f.write(line + '\n')
    return True


# ---- 红区执行闸门(2026-09-17 三区改造):claude_interface 红区调用在此排队,
# 本看板是唯一人工放行口。批准文件与命令 sha256 全等绑定,请求方原样重发才执行。
EXEC_GATE_DIR = '/var/lib/mdsim/gate_inbox'

# 行为策略·自动蒸馏(2026-09-17 去人工化):周报复核视图数据源。
# revoke 走 evolution/behavior_strategies.py 落账(单写者语义不破);
# 懒导入——演化层异常不得拖死看板。
EVOLUTION_DIR = os.path.abspath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'evolution'))

def _bstrat():
    import importlib
    if EVOLUTION_DIR not in sys.path:
        sys.path.insert(0, EVOLUTION_DIR)
    return importlib.import_module('behavior_strategies')

def _list_exec_gate():
    items = []
    try:
        names = sorted(os.listdir(EXEC_GATE_DIR))
    except OSError:
        return items
    for n in names:
        if not n.endswith('.json') or n.endswith('.decision.json'):
            continue
        try:
            with open(os.path.join(EXEC_GATE_DIR, n)) as f:
                req = json.load(f)
            if not isinstance(req, dict):
                continue
        except Exception:
            continue
        gid = n[:-5]
        resolution = None
        for suffix, consumed in (('.decision.json', False),
                                 ('.decision.consumed', True)):
            dp = os.path.join(EXEC_GATE_DIR, gid + suffix)
            if os.path.exists(dp):
                try:
                    with open(dp) as f:
                        d = json.load(f)
                    resolution = {'decision': d.get('decision'),
                                  'ts': d.get('ts'), 'consumed': consumed}
                except Exception:
                    pass
                break
        req['gate_id'] = gid
        req['resolution'] = resolution
        items.append(req)
    items.sort(key=lambda r: r.get('ts', ''), reverse=True)
    return items[:100]

def _resolve_exec_gate(gid, decision):
    if not isinstance(gid, str) or not re.fullmatch(r'[0-9a-f]{16}', gid):
        return False, 'bad gate id (want 16 hex chars)'
    if decision not in ('approve', 'deny'):
        return False, 'decision must be approve|deny'
    req_path = os.path.join(EXEC_GATE_DIR, gid + '.json')
    try:
        with open(req_path) as f:
            req = json.load(f)
    except Exception:
        return False, 'unknown gate id'
    h = req.get('hash')
    if not isinstance(h, str) or not h.startswith(gid):
        return False, 'request hash mismatch'
    if os.path.exists(os.path.join(EXEC_GATE_DIR, gid + '.decision.json')) or \
            os.path.exists(os.path.join(EXEC_GATE_DIR, gid + '.decision.consumed')):
        return False, 'already resolved'
    dec_path = os.path.join(EXEC_GATE_DIR, gid + '.decision.json')
    tmp = dec_path + '.tmp.%d' % os.getpid()
    from datetime import datetime
    with open(tmp, 'w') as f:
        json.dump({'decision': decision, 'hash': h,
                   'ts': datetime.now().isoformat(), 'by': 'board'}, f)
    os.replace(tmp, dec_path)
    return True, 'ok'


# 批准唤醒闭环(2026-09-20): 看板批卡只落 .decision.json,但 dsh 里的 PA 已结束
# 回合在等人工回话——批了没人接,用户还得回会话手喊。落裁决后自动把「已批准,
# 请原样重发」注入最近的 dsh 会话(session.prompt queue),PA 下回合重发即命中
# 哈希执行。唤醒是尽力而为:dsh 不在/无会话/接口变形时静默失败,绝不拖垮看板。
DSH_WEB_URL = os.environ.get('DSH_WEB_URL', 'http://127.0.0.1:3091')
GATE_WAKE_ENABLED = os.environ.get('MD_GATE_WAKE', '1') != '0'


def _dsh_rpc(method, payload, timeout=8):
    body = {'type': 'client-request', 'rpcId': 'gatewake-%d' % int(time.time() * 1000),
            'method': method, 'payload': payload}
    req = _ureq.Request(DSH_WEB_URL + '/api/' + method,
                        data=json.dumps(body).encode('utf-8'), method='POST')
    req.add_header('Content-Type', 'application/json')
    with _ureq.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def _gate_wake(gid, decision):
    """裁决落账后唤醒最近的主会话(非 subagent/非 blank)。后台线程执行。"""
    if not GATE_WAKE_ENABLED or not isinstance(gid, str):
        return

    def run():
        try:
            with open(os.path.join(EXEC_GATE_DIR, gid + '.json')) as f:
                cmd = str(json.load(f).get('cmd') or '')
        except Exception:
            cmd = ''
        try:
            r = _dsh_rpc('session.list', {})
            res = r.get('result') or {}
            items = (res.get('value') or {}).get('items') or res.get('items') or []
            cands = [i for i in items if not i.get('origin') and not i.get('blank')]
            if not cands:
                return
            sid = max(cands, key=lambda i: i.get('updatedAt') or 0)['sessionId']
            if decision == 'approve':
                text = ('[看板自动通知] 红区闸卡 %s 已被用户批准(一次性,绑定命令哈希)。'
                        '请立即原样重发该命令执行,不要改动任何参数:\n%s\n'
                        '(本消息由看板在用户点批准时自动注入)' % (gid, cmd))
            else:
                text = ('[看板自动通知] 红区闸卡 %s 已被用户拒绝。'
                        '不要重发该命令;请换方案或向用户说明。' % gid)
            _dsh_rpc('session.prompt', {'sessionId': sid, 'mode': 'queue',
                                        'content': [{'type': 'text', 'text': text}]})
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()


# 守护与自省层状态(2026-09-15): systemd is-active 无特权可查; Meta 报告读
# mdsim-data/memory/meta_health_report.json; 守护日志取末行做"最近动作"证据
GUARD_LOG = '/home/kkk/mdorch_deploy/spool/auto_followup3.log'
META_REPORT = os.path.join(paths.data_root(), 'memory', 'meta_health_report.json')

def _svc_active(name):
    import subprocess
    # 2026-10-08 本机适配:服务跑在用户级 systemd(mdagent-dsh-web/mdorch 等),
    # 先看 system 级(原作者部署),inactive 再回退 --user 查,避免运行中误报掉线
    for args in (['systemctl', 'is-active', name],
                 ['systemctl', '--user', 'is-active', name]):
        try:
            r = subprocess.run(args, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=5)
            state = r.stdout.decode().strip()
            if state == 'active':
                return 'active'
        except Exception:
            return 'unknown'
    return 'inactive'

def _guard_status():
    out = {'mdorch': _svc_active('mdorch'),
           'md_guard': _svc_active('md-guard'),
           'md_watchdog': _svc_active('md-watchdog')}
    try:
        lines = open(GUARD_LOG, encoding='utf-8', errors='replace')\
            .read().strip().splitlines()
        out['guard_last_line'] = lines[-1][:160] if lines else ''
        out['guard_log_age_sec'] = int(time.time() - os.path.getmtime(GUARD_LOG))
        # 守护只在告警时落行,静默即正常;但看板显示"最后一行"导致历史告警永久挂屏
        # (09-18:r35 09:41 起跑后 guard 安静,09:40 的"需人工"却挂了一整天)
        if out['guard_log_age_sec'] > 1800:
            out['guard_last_line'] = ''
    except OSError:
        out['guard_last_line'] = ''
        out['guard_log_age_sec'] = None
    try:
        m = json.load(open(META_REPORT, encoding='utf-8'))
        out['meta_overall'] = m.get('overall', '?')
        out['budget_tier'] = (m.get('budget') or {}).get('tier', '')
        out['meta_fresh'] = (time.time() - os.path.getmtime(META_REPORT)) < 7200
    except Exception:
        out['meta_overall'] = ''
        out['budget_tier'] = ''
        out['meta_fresh'] = False
    out['cron_meta'] = os.path.exists('/etc/cron.d/md-meta')
    out['cron_distill'] = os.path.exists('/etc/cron.d/md-distill')
    return out



def _read_auto_approve():
    try:
        with open(AUTO_APPROVE_FLAG, encoding='utf-8') as f:
            return json.load(f).get('enabled') is True
    except Exception:
        return False

def _write_auto_approve(enabled):
    with open(AUTO_APPROVE_FLAG, 'w', encoding='utf-8') as f:
        json.dump({'enabled': bool(enabled)}, f)


def _case_brief(prod_dir):
    """从 prod_dir 提取"这个 case 跑的什么":data 文件、力场文件、原子数、阶段/步数、最新进度。
    全部读失败静默降级,只返回能拿到的字段。"""
    brief = {}
    try:
        stages = parse_kinetic_stages(prod_dir)
        if stages:
            brief['stages'] = [name for name, _ in stages]
            brief['total_steps'] = sum(n for _, n in stages)
        inp = None
        try:
            names = set(os.listdir(prod_dir))
        except Exception:
            names = set()
        for name in ('production_slow.in', 'production.in'):
            if name in names:
                inp = os.path.join(prod_dir, name)
                break
        if not inp:
            # 兜底:case 目录输入文件名不统一(in.meltquench / *.in),取最新修改的一个
            cands = [n for n in names
                     if n.startswith('in.') or (n.endswith('.in') and not n.endswith('.in.json'))]
            if cands:
                cands.sort(key=lambda n: os.path.getmtime(os.path.join(prod_dir, n)),
                           reverse=True)
                inp = os.path.join(prod_dir, cands[0])
        if inp:
            brief['input_file'] = os.path.basename(inp)
            with open(inp, errors='ignore') as f:
                text = f.read(65536)
            m = re.search(r'^\s*read_data\s+(\S+)', text, re.M)
            if m:
                brief['data_file'] = m.group(1)
            m = re.search(r'pair_coeff[^\n]*?(\S*(?:ffield\S*|tersoff|reax\S*|\.ff)\S*)',
                          text, re.I)
            if m:
                brief['ff_file'] = m.group(1)
        if 'data_file' not in brief:
            datas = sorted(n for n in names if n.endswith('.data'))
            if datas:
                brief['data_file'] = datas[0] + ('(+%d)' % (len(datas) - 1) if len(datas) > 1 else '')
        for lc in ('production.stdout', 'production_slow.stdout', 'log.lammps',
                   'log_production_slow.lammps', 'production.log'):
            lp = os.path.join(prod_dir, lc)
            if os.path.exists(lp) and os.path.getsize(lp) > 0:
                brief['log_file'] = lc
                n = parse_atom_count(lp)
                if n:
                    brief['atoms'] = n
                rows = parse_log_tail(lp, 3)
                if rows:
                    brief['step'] = rows[-1].get('step', 0)
                    brief['temp'] = round(rows[-1].get('temp', 0), 1)
                break
    except Exception:
        pass
    return brief


def build_graph():
    """知识关系图:记忆层(atoms/scenarios/SOP)+演化层(提案/LEDGER)+kit 策略学习
    合并为 {nodes, edges}。节点带 ts 供前端按时间回放进化过程;
    2026-09-19 进化语义接入:atoms 去重并带 level(L1 摩擦/L2 经验)/distilled(融合核)/
    dead_ts(superseded_at=被吸收时刻);融合边(旧原子→蒸馏核)+ 各边出生时间戳;
    L3 回放考场(replay_scores.json)裁决节点。缺文件/坏行一律降级为空,不打穿看板。"""
    mdir = paths.memory_dir(make=False)
    nodes, edges = [], []

    # L1=摩擦观测原子(observe 采集面),L2=其余经验原子;distilled-*=蒸馏融合核(L3)
    def _atom_level(kind):
        if kind.startswith('friction-') or kind in ('flow-gate-violation', 'user-correction'):
            return 1
        if kind.startswith('distilled-'):
            return 3
        return 2

    atoms_by_id = {}
    atom_node_by_id = {}
    atom_ts = {}
    fused_pairs = {}
    try:
        with open(os.path.join(mdir, 'atoms.jsonl'), encoding='utf-8', errors='replace') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    a = json.loads(line)
                except ValueError:
                    continue
                aid = str(a.get('id', ''))
                if not aid:
                    continue
                nid = 'atom:' + aid
                atoms_by_id[aid] = nid
                kind = str(a.get('kind', 'atom'))
                if kind == 'recovery-outcome':
                    continue  # 僵尸排气不进图谱(2026-10-08 方案A)
                ts = a.get('t')
                atom_ts[aid] = ts
                sup_by = str(a.get('superseded_by') or '')
                sup_at = a.get('superseded_at')
                # 同 id 多行(重复 supersede 记账)以后行为准,只留一个节点
                atom_node_by_id[aid] = {
                    'id': nid, 'type': 'atom',
                    'label': kind,
                    'sublabel': str(a.get('fact', ''))[:60],
                    'ts': ts, 'level': _atom_level(kind),
                    'distilled': kind.startswith('distilled-'),
                    'dead_ts': sup_at,
                    'detail': {'fact': str(a.get('fact', '')),
                               'refs': a.get('refs', []),
                               'kind': kind,
                               'axes': a.get('axes') or {},
                               'superseded_by': sup_by,
                               'supersede_reason': str(a.get('supersede_reason') or ''),
                               'superseded_at': sup_at}}
                if sup_by:
                    key = (aid, sup_by)
                    if key not in fused_pairs or (sup_at or 0) < (fused_pairs[key] or 0):
                        fused_pairs[key] = sup_at
    except Exception:
        pass
    for aid in atoms_by_id:
        if aid in atom_node_by_id:
            nodes.append(atom_node_by_id[aid])

    # 融合边:旧原子 --融合(被吸收)--> 蒸馏核;出生=superseded_at
    fused_edges = 0
    for (old, new), sup_at in fused_pairs.items():
        if old in atoms_by_id and new in atoms_by_id:
            edges.append({'from': atoms_by_id[old], 'to': atoms_by_id[new],
                          'label': '融合', 'ts': sup_at})
            fused_edges += 1

    signatures = []
    try:
        with open(os.path.join(mdir, 'scenarios.json'), encoding='utf-8') as f:
            for sc in json.load(f):
                sig = str(sc.get('signature', ''))
                if not sig:
                    continue
                signatures.append(sig)
                nid = 'scn:' + sig
                nodes.append({'id': nid, 'type': 'scenario', 'label': sig,
                              'sublabel': '命中 %d 次' % sc.get('count', 0), 'ts': None,
                              'detail': {'examples': sc.get('examples', [])[:5]}})
                for aid in dict.fromkeys(str(x) for x in sc.get('atom_ids', [])):
                    if aid in atoms_by_id:
                        edges.append({'from': nid, 'to': atoms_by_id[aid], 'label': '归纳',
                                      'ts': atom_ts.get(aid)})
    except Exception:
        pass

    if os.path.exists(os.path.join(mdir, 'SOP.md')):
        nodes.append({'id': 'sop', 'type': 'sop', 'label': 'SOP.md',
                      'sublabel': '沉淀的处置手册', 'ts': None, 'detail': {}})
        for sig in signatures:
            edges.append({'from': 'scn:' + sig, 'to': 'sop', 'label': '沉淀'})

    ledger = {}
    try:
        with open(os.path.join(mdir, 'LEDGER.jsonl'), encoding='utf-8', errors='replace') as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get('slug'):
                    ledger[str(e['slug'])] = e
    except Exception:
        pass

    def _tokens(s):
        return set(t for t in re.split(r'[-_\s]+', s.lower()) if len(t) >= 4)

    try:
        pdir = os.path.join(mdir, 'proposals')
        for name in sorted(os.listdir(pdir)):
            meta_fp = os.path.join(pdir, name, 'meta.json')
            if not os.path.isdir(os.path.join(pdir, name)):
                continue
            meta = {}
            try:
                with open(meta_fp, encoding='utf-8') as f:
                    meta = json.load(f)
            except Exception:
                pass
            slug = name[11:] if re.match(r'\d{4}-\d{2}-\d{2}-', name) else name
            led = ledger.get(slug, {})
            title = ''
            try:
                with open(os.path.join(pdir, name, 'proposal.md'), encoding='utf-8',
                          errors='replace') as f:
                    title = f.readline().lstrip('# ').strip()
            except Exception:
                pass
            nid = 'prop:' + slug
            nodes.append({'id': nid, 'type': 'proposal', 'label': slug,
                          'sublabel': title or str(meta.get('class', '')),
                          'ts': led.get('ts') or name[:10],
                          'result': led.get('result', 'DRAFT'),
                          'detail': {'class': str(meta.get('class', '')),
                                     'tier': str(meta.get('tier', '')),
                                     'root': str(meta.get('root', '')),
                                     'reason': str(led.get('reason', ''))}})
            ptoks = _tokens(slug + ' ' + str(meta.get('class', '')))
            for sig in signatures:
                if ptoks & _tokens(sig):
                    edges.append({'from': 'scn:' + sig, 'to': nid, 'label': '催生提案',
                                  'ts': led.get('ts') or name[:10] or None})
    except Exception:
        pass

    # kit 策略学习:策略节点(大小=uses,色=success_rate)+ 结账历史 + 演化压制
    try:
        if os.path.exists(DB_FILE):
            with open(DB_FILE, encoding='utf-8') as f:
                db = json.load(f)
        else:
            # 无 db 文件=全新大脑:kit load_db 语义是默认六策略在役,
            # 图谱应与之一致(否则新机首次部署图上无策略节点,笔记连边断)
            db = _kit_default_db()
        if db:
            for sid, s in (db.get('strategies') or {}).items():
                if not isinstance(s, dict):
                    continue
                nid = 'strat:' + str(sid)
                nodes.append({'id': nid, 'type': 'strategy',
                              'label': '%s · %s' % (sid, s.get('name', '')),
                              'sublabel': '胜率 %.2f · 用 %d 次' % (s.get('success_rate', 0.5),
                                                                  s.get('uses', 0)),
                              'ts': None,
                              'detail': {'success_rate': s.get('success_rate', 0.5),
                                         'uses': s.get('uses', 0),
                                         'root_causes': s.get('root_causes', [])}})
            for i, h in enumerate(db.get('history') or []):
                if not isinstance(h, dict):
                    continue
                sid = str(h.get('strategy', ''))
                nid = 'att:%d' % i
                nodes.append({'id': nid, 'type': 'attempt',
                              'label': str(h.get('outcome', 'pending')),
                              'sublabel': '%s @ %s' % (h.get('root_cause', ''),
                                                       h.get('case_id', '')),
                              'ts': h.get('ts'),
                              'result': str(h.get('outcome', 'pending')),
                              'detail': dict(h)})
                if 'strat:' + sid in {n['id'] for n in nodes}:
                    edges.append({'from': nid, 'to': 'strat:' + sid,
                                  'label': str(h.get('root_cause', '')),
                                  'ts': h.get('ts')})
            for key, adj in (db.get('strategy_adjustments') or {}).items():
                sid = str(key).split(':', 1)[0]
                pen = adj.get('penalty', 0) if isinstance(adj, dict) else adj
                nid = 'adj:' + str(key)
                nodes.append({'id': nid, 'type': 'adjustment',
                              'label': '压制 %.2f' % (pen if isinstance(pen, (int, float)) else 0),
                              'sublabel': str(key), 'ts': None,
                              'detail': {'key': str(key),
                                         'penalty': pen}})
                edges.append({'from': nid, 'to': 'strat:' + sid, 'label': '演化压制'})
                # 压制提案 ↔ 压制项:slug 以 strategy-weight-<sid> 开头的提案
                for n in nodes:
                    if n['type'] == 'proposal' and n['label'].startswith('strategy-weight-' + sid):
                        edges.append({'from': n['id'], 'to': nid, 'label': '生效'})
    except Exception:
        pass

    # RESEARCH 研判笔记(CORAL notes 模式,2026-09-02):首行 <!-- JSON --> 机读头
    try:
        ndir = os.path.join(mdir, 'notes')
        for name in sorted(os.listdir(ndir)):
            if not name.endswith('.md'):
                continue
            hdr = {}
            try:
                with open(os.path.join(ndir, name), encoding='utf-8',
                          errors='replace') as f:
                    first = f.readline().strip()
                m = re.match(r'<!--\s*(\{.*\})\s*-->', first)
                if m:
                    hdr = json.loads(m.group(1))
            except Exception:
                continue
            if hdr.get('type') != 'research-note':
                continue
            nid = 'note:' + name
            nodes.append({'id': nid, 'type': 'note',
                          'label': '研判 · %s' % str(hdr.get('root_cause', '')),
                          'sublabel': '%s @ %s' % (hdr.get('outcome', ''),
                                                   hdr.get('case_id', '')),
                          'ts': hdr.get('ts'),
                          'result': str(hdr.get('outcome', '')),
                          'detail': {'file': 'notes/' + name,
                                     'case_id': str(hdr.get('case_id', '')),
                                     'root_cause': str(hdr.get('root_cause', '')),
                                     'strategy': str(hdr.get('strategy', '')),
                                     'outcome': str(hdr.get('outcome', ''))}})
    except Exception:
        pass

    # L3 蒸馏层(2026-09-18 图谱接入):知识名片 + 行为策略——
    # 图谱上要能看到"蒸馏过程":atom/scenario →(蒸馏)→ card →(生效)→ bstrat
    card_ids = set()
    try:
        with open(os.path.join(mdir, 'knowledge_cards.jsonl'),
                  encoding='utf-8', errors='replace') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    c = json.loads(line)
                except ValueError:
                    continue
                cid = str(c.get('id', ''))
                if not cid:
                    continue
                nid = 'card:' + cid
                card_ids.add(cid)
                nodes.append({'id': nid, 'type': 'card',
                              'label': str(c.get('title', cid)),
                              'sublabel': '%s · 事实 %d 条' % (str(c.get('category', '')),
                                                              len(c.get('facts') or [])),
                              'ts': c.get('generated_ts') or c.get('last_ts'),
                              'detail': {'category': str(c.get('category', '')),
                                         'kind': str(c.get('kind', '')),
                                         'facts': [str(x) for x in (c.get('facts') or [])[:8]],
                                         'refs': [str(x) for x in (c.get('refs') or [])[:12]],
                                         'count': c.get('count', 0),
                                         'scenario_count': c.get('scenario_count', 0),
                                         'reviewed': bool(c.get('reviewed'))}})
                # 蒸馏来源边:卡片 ← 其组成原子(最多 6 条,防边爆炸)
                cts = c.get('generated_ts') or c.get('last_ts')
                for aid in dict.fromkeys(str(x) for x in (c.get('atom_ids') or [])[:6]):
                    if aid in atoms_by_id:
                        edges.append({'from': atoms_by_id[aid], 'to': nid, 'label': '蒸馏',
                                      'ts': cts})
                # 卡片 kind ≈ 场景签名:命中即连"升华"边
                ksig = str(c.get('kind', ''))
                if ksig and ksig in signatures:
                    edges.append({'from': 'scn:' + ksig, 'to': nid, 'label': '升华',
                                  'ts': cts})
    except Exception:
        pass

    try:
        with open(os.path.join(mdir, 'behavior_strategies.json'), encoding='utf-8') as f:
            bstrats = json.load(f).get('strategies') or []
        for bs in bstrats:
            if not isinstance(bs, dict):
                continue
            sid = str(bs.get('sid', ''))
            if not sid:
                continue
            evals = bs.get('evals') or []
            last_eval = evals[-1].get('count') if evals and isinstance(evals[-1], dict) else None
            nodes.append({'id': 'bstrat:' + sid, 'type': 'bstrat',
                          'label': str(bs.get('title', sid))[:40],
                          'sublabel': '%s · 后验 %s · 基线 %s' % (
                              str(bs.get('status', '')),
                              last_eval if last_eval is not None else '-',
                              bs.get('baseline_7d', '-')),
                          'ts': bs.get('created_ts'),
                          'result': 'success' if bs.get('status') == 'active' else 'pending',
                          'detail': {'rule': str(bs.get('rule', '')),
                                     'source': str(bs.get('source', '')),
                                     'status': str(bs.get('status', '')),
                                     'baseline_7d': bs.get('baseline_7d'),
                                     'eval_counts': [e.get('count') for e in evals
                                                     if isinstance(e, dict)][-8:]}})
            # 生效来源边:evidence_refs 里的提案目录 → prop 节点
            for ref in bs.get('evidence_refs') or []:
                mslug = re.search(r'proposals/(?:\d{4}-\d{2}-\d{2}-)?([^/\s]+)', str(ref))
                if mslug and 'prop:' + mslug.group(1) in {x['id'] for x in nodes}:
                    edges.append({'from': 'prop:' + mslug.group(1), 'to': 'bstrat:' + sid,
                                  'label': '蒸馏生效', 'ts': bs.get('created_ts')})
    except Exception:
        pass

    # case 作业节点:registry 登记 + 当前 state 任务;读 prod_dir 补齐"跑的什么"
    # (data 文件 / 力场 / 原子数 / 阶段步数 / 最新进度)
    case_ids = set()

    def _add_case(case_id, project='', prod_dir='', location='local', ts=None, extra=None):
        if not case_id or case_id in case_ids:
            return
        case_ids.add(case_id)
        detail = {'project': project, 'prod_dir': prod_dir, 'location': location}
        if extra:
            detail.update(extra)
        sub = project or prod_dir
        if prod_dir and os.path.isdir(prod_dir):
            brief = _case_brief(prod_dir)
            detail.update(brief)
            bits = [b for b in (project, brief.get('data_file', ''),
                                brief.get('ff_file', ''),
                                '%s 原子' % brief['atoms'] if brief.get('atoms') else '')
                    if b]
            if brief.get('stages'):
                bits.append('%d 阶段/%s 步' % (len(brief['stages']),
                                               brief.get('total_steps', '?')))
            if brief.get('step'):
                bits.append('跑到 %s' % brief['step'])
            sub = ' · '.join(str(b) for b in bits) or prod_dir
        nodes.append({'id': 'case:' + case_id, 'type': 'case', 'label': case_id,
                      'sublabel': sub, 'ts': ts, 'detail': detail})

    try:
        for j in registry.load().get('jobs', []):
            if not isinstance(j, dict):
                continue
            loc = j.get('location') or {}
            _add_case(str(j.get('case_id', '')), str(j.get('project', '')),
                      str(j.get('prod_dir', '')), str(loc.get('type', 'local')),
                      j.get('registered_at'),
                      {'scheduler': loc.get('cluster', ''), 'jobid': str(loc.get('jobid', '')),
                       'registered_by': str(j.get('registered_by', ''))})
    except Exception:
        pass
    try:
        st = get_state().get('task', {})
        if st.get('case_id'):
            _add_case(str(st['case_id']), '', str(st.get('prod_dir', '')), 'local', None,
                      {'data_file': str(st.get('data_file', '')),
                       'ff_file': str(st.get('ff_file', '')),
                       'cores': st.get('cores', 0)})
    except Exception:
        pass

    # case ↔ 记忆/学习:atom refs、history case_id 命中即连边
    for n in list(nodes):
        if n['type'] == 'atom':
            for cid in case_ids:
                if any(cid in str(r) for r in (n['detail'].get('refs') or [])):
                    edges.append({'from': n['id'], 'to': 'case:' + cid, 'label': '观测自',
                                  'ts': n.get('ts')})
        elif n['type'] == 'attempt':
            cid = str(n['detail'].get('case_id', ''))
            if cid in case_ids:
                edges.append({'from': n['id'], 'to': 'case:' + cid, 'label': '恢复于',
                              'ts': n.get('ts')})
        elif n['type'] == 'note':
            nts = n.get('ts')
            cid = str(n['detail'].get('case_id', ''))
            if cid in case_ids:
                edges.append({'from': n['id'], 'to': 'case:' + cid, 'label': '研判于',
                              'ts': nts})
            sid = str(n['detail'].get('strategy', ''))
            if sid and 'strat:' + sid in {x['id'] for x in nodes}:
                edges.append({'from': n['id'], 'to': 'strat:' + sid, 'label': '采用',
                              'ts': nts})

    # L3 回放考场(2026-09-19 接入):replay_eval.py 的成绩单 → 考试裁决节点;
    # 候选 (root_cause, strategy) 从 kit 策略节点连"赴考"边,裁决色由 result 承载
    try:
        rp = os.path.join(paths.CODE_ROOT, 'evolution', 'replay_scores.json')
        with open(rp, encoding='utf-8') as f:
            rs = json.load(f)
        node_ids = {n['id'] for n in nodes}
        gen_ts = rs.get('generated_ts')
        for c in rs.get('candidates') or []:
            rc = str(c.get('root_cause', ''))
            sid = str(c.get('strategy', ''))
            if not rc or not sid:
                continue
            nid = 'exam:%s:%s' % (rc, sid)
            seen = c.get('seen') or {}
            hold = c.get('holdout') or {}
            hint = c.get('graduation_hint') or {}
            status = str(c.get('status', ''))
            passed = bool(hint.get('hit_ok') and hint.get('fp_ok'))
            result = 'success' if passed else ('fail' if status == 'scored' else 'pending')
            nodes.append({'id': nid, 'type': 'exam', 'level': 3,
                          'label': '考场 %s·%s' % (rc, sid),
                          'sublabel': '%s · 命中 %s · 误报 %s · 开火 %d 次' % (
                              status if status else 'untested',
                              seen.get('hit_rate') if seen.get('hit_rate') is not None else '-',
                              seen.get('fp_rate') if seen.get('fp_rate') is not None else '-',
                              seen.get('fires') or 0),
                          'ts': gen_ts, 'result': result,
                          'detail': {'root_cause': rc, 'strategy': sid, 'status': status,
                                     'seen': seen, 'holdout': hold,
                                     'graduation_hint': hint,
                                     'history_rows': (rs.get('history') or {}).get('rows'),
                                     'exam_ready': (rs.get('atoms') or {}).get('exam_ready')}})
            if 'strat:' + sid in node_ids:
                edges.append({'from': 'strat:' + sid, 'to': nid, 'label': '赴考',
                              'ts': gen_ts})
    except Exception:
        pass

    # L0 外部语料层(2026-09-20 接入): AI4Science md-error-corpus 落地 external_corpus/,
    # 图上呈现为「语料源 + 12 类别」节点;疼痛类别连到对应根因的考场节点(供弹边)——
    # 外部知识经考场入环的可视化。语料静态,聚合按进程单例缓存(mtime 失效)。
    try:
        ext_dir = os.path.join(paths.data_root(), 'external_corpus')
        cache_fp = os.path.join(ext_dir, '.graph_cache.json')
        agg = None
        src_mt = max((os.path.getmtime(os.path.join(ext_dir, f))
                      for f in ('lammps_answered.jsonl', 'gromacs_answered.jsonl')
                      if os.path.exists(os.path.join(ext_dir, f))), default=0)
        try:
            if os.path.exists(cache_fp) and os.path.getmtime(cache_fp) >= src_mt:
                with open(cache_fp, encoding='utf-8') as f:
                    agg = json.load(f)
        except Exception:
            agg = None
        if agg is None:
            from collections import Counter
            cats, total = Counter(), 0
            for fn in ('lammps_answered.jsonl', 'gromacs_answered.jsonl'):
                fp = os.path.join(ext_dir, fn)
                if not os.path.exists(fp):
                    continue
                with open(fp, encoding='utf-8', errors='replace') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            r = json.loads(line)
                        except ValueError:
                            continue
                        total += 1
                        cats[str(r.get('category') or '其他')] += 1
            agg = {'total': total, 'cats': dict(cats), 'ts': src_mt or time.time()}
            try:
                tmp = cache_fp + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(agg, f, ensure_ascii=False)
                os.replace(tmp, cache_fp)
            except OSError:
                pass
        if agg.get('total'):
            land_ts = agg.get('ts') or time.time()
            nodes.append({'id': 'corpus:ai4science', 'type': 'corpus',
                          'label': '外部语料 · AI4Science',
                          'sublabel': '%d 条 · %d 类别 · CC BY-NC-SA(unverified)'
                                      % (agg['total'], len(agg['cats'])),
                          'ts': land_ts, 'level': 0,
                          'detail': {'records': agg['total'],
                                     'categories': agg['cats'],
                                     'license': 'CC BY-NC-SA 4.0(代码 MIT)',
                                     'path': 'mdsim-data/external_corpus/',
                                     'tool': 'corpus_lookup.py "错误行" [--engine] [--top]',
                                     'verified': False}})
            # 类别→三大根因映射(疼痛直连): 供弹边指向对应考场节点
            PAIN_MAP = {'体系爆炸': ('general_instability', 'atomic_ejection'),
                        '温控与压控': ('extreme_temp',),
                        '电荷与自由能': ('QEq_instability',)}
            node_ids = {n['id'] for n in nodes}
            for cat, cnt in sorted(agg['cats'].items(), key=lambda x: -x[1]):
                nid = 'extcat:' + cat
                nodes.append({'id': nid, 'type': 'extcat', 'label': cat,
                              'sublabel': '%d 条' % cnt, 'ts': land_ts, 'level': 0,
                              'detail': {'count': cnt, 'corpus': 'ai4science'}})
                edges.append({'from': 'corpus:ai4science', 'to': nid,
                              'label': '收录', 'ts': land_ts})
                for rc in PAIN_MAP.get(cat, ()):
                    for on in list(nodes):
                        if on['type'] == 'exam' and on['id'].startswith('exam:%s:' % rc):
                            edges.append({'from': nid, 'to': on['id'],
                                          'label': '供弹', 'ts': land_ts})
    except Exception:
        pass

    return {'nodes': nodes, 'edges': edges,
            'stats': {'atoms': sum(1 for n in nodes if n['type'] == 'atom'),
                      'scenarios': sum(1 for n in nodes if n['type'] == 'scenario'),
                      'proposals': sum(1 for n in nodes if n['type'] == 'proposal'),
                      'strategies': sum(1 for n in nodes if n['type'] == 'strategy'),
                      'notes': sum(1 for n in nodes if n['type'] == 'note'),
                      'cards': sum(1 for n in nodes if n['type'] == 'card'),
                      'bstrats': sum(1 for n in nodes if n['type'] == 'bstrat'),
                      'cases': sum(1 for n in nodes if n['type'] == 'case'),
                      'exams': sum(1 for n in nodes if n['type'] == 'exam'),
                      'fused': fused_edges,
                      'l1': sum(1 for n in nodes if n.get('level') == 1),
                      'l2': sum(1 for n in nodes if n.get('level') == 2),
                      'l3': sum(1 for n in nodes if n.get('level') == 3)},
            'memory_dir': mdir}


KNOWLEDGE_CARDS_FILE = os.path.join(paths.memory_dir(False), 'knowledge_cards.jsonl')
KNOWLEDGE_REVIEWS_FILE = os.path.join(paths.memory_dir(False), 'knowledge_reviews.json')
USER_GATES_FILE = os.path.join(BASE, '.v3.3_user_gates.json')


def build_knowledge_cards():
    """知识名片(LLM+wiki,2026-09-13): 只读组合 knowledge_cards.jsonl + 人工核状态
    + kit 用户闸 pending(待拍板清单) + LEDGER 账。缺文件降级空,永不抛。"""
    cards = []
    try:
        with open(KNOWLEDGE_CARDS_FILE, encoding='utf-8', errors='replace') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    c = json.loads(line)
                except Exception:
                    continue
                if isinstance(c, dict) and c.get('id'):
                    cards.append(c)
    except OSError:
        pass

    pending_gates = []
    try:
        g = json.load(open(USER_GATES_FILE, encoding='utf-8', errors='replace'))
        for x in (g.get('gates') or []):
            if x.get('status') == 'pending':
                pending_gates.append({
                    'id': x.get('id', ''), 'kind': x.get('kind', ''),
                    'question': str(x.get('question', ''))[:200],
                    'ref': str(x.get('ref', ''))[:160],
                    'created_ts': x.get('created_ts'),
                    'source': x.get('source', ''),
                })
    except Exception:
        pass

    ledger = []
    try:
        with open(os.path.join(paths.memory_dir(False), 'LEDGER.jsonl'),
                  encoding='utf-8', errors='replace') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        ledger.append(json.loads(line))
                    except Exception:
                        pass
    except OSError:
        pass

    n_reviewed = sum(1 for c in cards if c.get('reviewed_by'))
    n_distilled = sum(1 for c in cards if c.get('distill'))
    by_cat = {}
    for c in cards:
        by_cat[c.get('category', '其他')] = by_cat.get(c.get('category', '其他'), 0) + 1

    taxonomy = None
    try:
        taxonomy = json.load(open(
            os.path.join(os.path.dirname(KNOWLEDGE_CARDS_FILE),
                         'knowledge_taxonomy.json'),
            encoding='utf-8', errors='replace'))
    except Exception:
        pass
    return {'cards': cards, 'pending_gates': pending_gates, 'ledger': ledger[-20:],
            'taxonomy': taxonomy,
            'stats': {'total': len(cards), 'distilled': n_distilled,
                      'reviewed': n_reviewed, 'pending_gates': len(pending_gates),
                      'by_category': by_cat}}


def _parse_hms(ts):
    """'YYYY-MM-DDTHH:MM:SS' → epoch;不可解析返回 None。"""
    try:
        return time.mktime(time.strptime(str(ts), '%Y-%m-%dT%H:%M:%S'))
    except Exception:
        return None


# 深挖修复(2026-09-15): 重端点 5s TTL 缓存——前端轮询密集而数据秒级不变,
# 每次请求全量重算(graph/evolution/tasks)白烧 CPU 还拖慢响应
_API_CACHE = {}
_API_CACHE_LOCK = threading.Lock()


def _cached(key, builder, ttl=5):
    now = time.time()
    with _API_CACHE_LOCK:
        ent = _API_CACHE.get(key)
        if ent and now - ent[0] < ttl:
            return ent[1]
    data = builder()
    with _API_CACHE_LOCK:
        _API_CACHE[key] = (now, data)
    return data


def build_evolution_metrics():
    """进化程度量化记分卡(2026-09-02)。全部由既有数据算出,不改写入侧:
    kit db history/settled_ts + memory 层 atoms/scenarios/notes/SOP + LEDGER。
    坏文件/缺字段一律降级为 None,前端显示「—」。"""
    now = time.time()
    BUCKETS = 6
    SPAN = 5 * 86400  # 6 桶 × 5 天 = 近 30 天
    cards, trends = [], {}

    def _bucket(t):
        if t is None or t > now + 3600:
            return None
        i = int((now - t) // SPAN)
        return BUCKETS - 1 - i if 0 <= i < BUCKETS else None

    def _trend(points):  # buckets → 保留 None 的序列,前端断线处理
        return points

    # ---------- kit 策略学习 ----------
    db = {}
    try:
        with open(DB_FILE, encoding='utf-8') as f:
            db = json.load(f)
        if not isinstance(db, dict):
            db = {}
    except Exception:
        pass
    history = [h for h in (db.get('history') or []) if isinstance(h, dict)]
    settled = [h for h in history if h.get('outcome') in ('success', 'fail')]

    # 1) 恢复胜率:全部 + 分桶趋势(按结账时刻,无 settled_ts 退 attempt ts)
    wins = sum(1 for h in settled if h['outcome'] == 'success')
    win_rate = round(wins / len(settled), 3) if settled else None
    wr_buckets = [[] for _ in range(BUCKETS)]
    for h in settled:
        b = _bucket(_parse_hms(h.get('settled_ts')) or _parse_hms(h.get('ts')))
        if b is not None:
            wr_buckets[b].append(1 if h['outcome'] == 'success' else 0)
    trends['win_rate'] = _trend([round(sum(x) / len(x), 2) if x else None
                                 for x in wr_buckets])
    cards.append({'key': 'win_rate', 'name': '恢复胜率',
                  'value': '%.0f%%' % (win_rate * 100) if win_rate is not None else '—',
                  'hint': '已结账尝试 %d 条' % len(settled)})

    # 2) 一次修复率:每 case 首条已结账尝试即成功的比例(学习越早选对策略越高)
    by_case = {}
    for h in settled:
        t = _parse_hms(h.get('ts'))
        by_case.setdefault(str(h.get('case_id', '')), []).append((t or 0, h))
    first_fix, case_total = 0, 0
    ff_buckets = [[] for _ in range(BUCKETS)]
    for cid, rows in by_case.items():
        rows.sort(key=lambda x: x[0])
        if not cid:
            continue
        case_total += 1
        ok = rows[0][1]['outcome'] == 'success'
        first_fix += 1 if ok else 0
        b = _bucket(rows[0][0] or None)
        if b is not None:
            ff_buckets[b].append(1 if ok else 0)
    first_fix_rate = round(first_fix / case_total, 3) if case_total else None
    trends['first_fix'] = _trend([round(sum(x) / len(x), 2) if x else None
                                  for x in ff_buckets])
    cards.append({'key': 'first_fix', 'name': '一次修复率',
                  'value': '%.0f%%' % (first_fix_rate * 100) if first_fix_rate is not None else '—',
                  'hint': '覆盖 %d 个 case' % case_total})

    # 3) 同因复发率:fail 后 7 天内同 root_cause 再 fail 的比例(应随学习下降)
    fails = sorted((h for h in settled if h['outcome'] == 'fail'),
                   key=lambda h: str(h.get('ts', '')))
    recurred, fail_total = 0, 0
    for i, h in enumerate(fails):
        t0 = _parse_hms(h.get('ts'))
        if t0 is None:
            continue
        fail_total += 1
        for h2 in fails[i + 1:]:
            t1 = _parse_hms(h2.get('ts'))
            if t1 is None:
                continue
            if t1 - t0 > 7 * 86400:
                break
            if h2.get('root_cause') == h.get('root_cause'):
                recurred += 1
                break
    recurrence = round(recurred / fail_total, 3) if fail_total else None
    cards.append({'key': 'recurrence', 'name': '同因复发率',
                  'value': '%.0f%%' % (recurrence * 100) if recurrence is not None else '—',
                  'hint': 'fail 样本 %d 条 · 越低越好' % fail_total})

    # 4) 恢复耗时:settled_ts - ts 的中位小时数(2026-09-02 起新账才有)
    durations = []
    dur_buckets = [[] for _ in range(BUCKETS)]
    for h in settled:
        t0, t1 = _parse_hms(h.get('ts')), _parse_hms(h.get('settled_ts'))
        if t0 is None or t1 is None or t1 < t0:
            continue
        dur = (t1 - t0) / 3600.0
        durations.append(dur)
        b = _bucket(t1)
        if b is not None:
            dur_buckets[b].append(dur)
    durations.sort()
    med_dur = durations[len(durations) // 2] if durations else None
    trends['recover_hours'] = _trend([
        round(sorted(x)[len(x) // 2], 1) if x else None for x in dur_buckets])
    cards.append({'key': 'recover_hours', 'name': '恢复耗时(中位)',
                  'value': '%.1f h' % med_dur if med_dur is not None else '—',
                  'hint': '含 settled_ts 的账 %d 条 · 越低越好' % len(durations)})

    # 5) 后验置信度 + 偏离先验度
    strategies = db.get('strategies') or {}
    per_strat = {sid: sum(1 for h in settled if h.get('strategy') == sid)
                 for sid in strategies}
    total_settled = len(settled)
    dev = sum(abs(float(s.get('success_rate', 0.5)) - 0.5)
              for s in strategies.values() if isinstance(s, dict))
    mean_dev = round(dev / len(strategies), 3) if strategies else None
    cards.append({'key': 'posterior', 'name': '后验置信度',
                  'value': '%d 样本' % total_settled,
                  'hint': '40 条已结账≈充分训练'})
    cards.append({'key': 'deviation', 'name': '偏离先验度',
                  'value': '%.2f' % mean_dev if mean_dev is not None else '—',
                  'hint': 'Σ|胜率-0.5|/策略数 · 越大学得越多'})

    # ---------- 演化提案(LEDGER)----------
    mdir = paths.memory_dir(make=False)
    led_counts = {}
    try:
        with open(os.path.join(mdir, 'LEDGER.jsonl'), encoding='utf-8',
                  errors='replace') as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                r = str(e.get('result', ''))
                if r:
                    led_counts[r] = led_counts.get(r, 0) + 1
    except Exception:
        pass
    applied = led_counts.get('APPLIED', 0) + led_counts.get('AUTO_APPLIED', 0)
    decided = applied + led_counts.get('REJECTED', 0) + led_counts.get('ROLLED_BACK', 0)
    apply_rate = round(applied / decided, 3) if decided else None
    cards.append({'key': 'proposals', 'name': '提案采纳率',
                  'value': '%.0f%%' % (apply_rate * 100) if apply_rate is not None else '—',
                  'hint': '应用 %d / 裁决 %d · 回滚 %d' % (
                      applied, decided, led_counts.get('ROLLED_BACK', 0))})

    # ---------- 知识规模与增长 ----------
    atoms = []
    try:
        with open(os.path.join(mdir, 'atoms.jsonl'), encoding='utf-8',
                  errors='replace') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    a = json.loads(line)
                except ValueError:
                    continue
                if isinstance(a, dict):
                    atoms.append(a)
    except Exception:
        pass
    atom_buckets = [0] * BUCKETS
    for a in atoms:
        b = _bucket(a.get('t') if isinstance(a.get('t'), (int, float)) else None)
        if b is not None:
            atom_buckets[b] += 1
    # 累计曲线比增量更直观(知识只增不减)
    acc, cum = 0, []
    for x in atom_buckets:
        acc += x
        cum.append(acc)
    trends['atoms'] = cum
    scenarios = 0
    try:
        scenarios = len(json.load(open(os.path.join(mdir, 'scenarios.json'),
                                       encoding='utf-8')))
    except Exception:
        pass
    notes = 0
    try:
        notes = sum(1 for n in os.listdir(os.path.join(mdir, 'notes'))
                    if n.endswith('.md'))
    except Exception:
        pass
    sop_rules = 0
    try:
        with open(os.path.join(mdir, 'SOP.md'), encoding='utf-8') as f:
            sop_rules = sum(1 for ln in f if ln.startswith('## '))
    except Exception:
        pass
    cards.append({'key': 'knowledge', 'name': '知识规模',
                  'value': '%d atoms' % len(atoms),
                  'hint': '场景 %d · SOP 规则 %d · 笔记 %d' % (scenarios, sop_rules, notes)})

    # ---------- 合成进化指数(各维归一化,等权)----------
    subs = {}
    if win_rate is not None:
        subs['胜率'] = win_rate
    if first_fix_rate is not None:
        subs['一次修复'] = first_fix_rate
    if recurrence is not None:
        subs['低复发'] = 1.0 - recurrence
    subs['训练量'] = min(1.0, total_settled / 40.0)
    if mean_dev is not None:
        subs['先验偏离'] = min(1.0, mean_dev / 0.25)
    if apply_rate is not None:
        subs['演化吞吐'] = apply_rate
    subs['知识覆盖'] = min(1.0, len(atoms) / 50.0)
    index = round(100 * sum(subs.values()) / len(subs), 1) if subs else None
    trends['index'] = None  # 指数是当下截面,不造伪历史

    return {'index': index, 'subscores': subs, 'cards': cards, 'trends': trends,
            'ts': now}


def _sanitize(obj):
    """nan/inf 不是合法 JSON:递归替换为 None,防跑飞的日志数据击穿前端 JSON.parse。"""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize(v) for v in obj]
    return obj

# flow-agent.html 实时相位联动脚本(服务端注入:archify 重渲染后依然生效)。
# 父页面 postMessage({source:'md-dash',type:'live-phase',phase}) → 对应节点辉光 + 「▶ 当前」徽标
_FLOW_AGENT_LIVE_SCRIPT = """<script>
(function(){
  var MAP={PREFLIGHT:'preflight',LAUNCH:'launch',MONITOR:'monitor',ANALYZE:'analyze',DONE:'done',
    PREEMPTIVE_RECOVER:'preemptive',RESEARCH:'research',RECOVER:'recover',FAILED:'failed'};
  var st=document.createElement('style');
  st.textContent='.live-current{filter:drop-shadow(0 0 10px #22c55e)}'
    +'.live-current rect,.live-current path{stroke:#22c55e!important;stroke-width:3px!important}'
    +'.live-current.live-fail{filter:drop-shadow(0 0 10px #ef4444)}'
    +'.live-current.live-fail rect,.live-current.live-fail path{stroke:#ef4444!important}';
  document.head.appendChild(st);
  var cur=null,badgeEls=[];
  window.addEventListener('message',function(ev){
    var d=ev.data||{};
    if(d.source!=='md-dash'||d.type!=='live-phase')return;
    if(cur){cur.classList.remove('live-current','live-fail');cur=null;}
    badgeEls.forEach(function(e){e.remove();});badgeEls=[];
    var id=MAP[d.phase];if(!id)return;
    var g=document.getElementById('node-'+id);if(!g)return;
    g.classList.add('live-current');if(d.phase==='FAILED')g.classList.add('live-fail');
    cur=g;
    try{
      var svg=g.ownerSVGElement,bb=g.getBBox();
      var color=d.phase==='FAILED'?'#ef4444':'#22c55e';
      var label=d.phase==='FAILED'?'✖ 失败':'▶ 当前';
      var r=document.createElementNS('http://www.w3.org/2000/svg','rect');
      r.setAttribute('x',bb.x+bb.width/2-36);r.setAttribute('y',bb.y-28);
      r.setAttribute('width',72);r.setAttribute('height',20);r.setAttribute('rx',10);
      r.setAttribute('fill',color);
      var t=document.createElementNS('http://www.w3.org/2000/svg','text');
      t.setAttribute('x',bb.x+bb.width/2);t.setAttribute('y',bb.y-14);
      t.setAttribute('text-anchor','middle');
      t.setAttribute('style','font:700 12px sans-serif;fill:#fff');
      t.textContent=label;
      svg.appendChild(r);svg.appendChild(t);badgeEls=[r,t];
    }catch(e){}
  });
  window.addEventListener('load',function(){
    if(window.parent!==window)window.parent.postMessage({source:'md-flow-agent',type:'ready'},'*');
  });
})();
</script>"""


# flow-decision.html:AI 决策环实时子相位联动。优先看子相位(OBSERVE..DECIDE);
# 相位升到 PREEMPTIVE_RECOVER/RESEARCH 时改亮行动泳道对应节点
_FLOW_DECISION_LIVE_SCRIPT = """<script>
(function(){
  var SUB={OBSERVE:'observe',ANALYZE:'analyze',DETECT:'detect',EVALUATE:'evaluate',DECIDE:'decide'};
  var ESC={PREEMPTIVE_RECOVER:'preempt',RESEARCH:'research'};
  var st=document.createElement('style');
  st.textContent='.live-current{filter:drop-shadow(0 0 10px #22c55e)}'
    +'.live-current rect,.live-current path{stroke:#22c55e!important;stroke-width:3px!important}'
    +'.live-current.live-fail{filter:drop-shadow(0 0 10px #ef4444)}'
    +'.live-current.live-fail rect,.live-current.live-fail path{stroke:#ef4444!important}';
  document.head.appendChild(st);
  var cur=null,badgeEls=[];
  window.addEventListener('message',function(ev){
    var d=ev.data||{};
    if(d.source!=='md-dash'||d.type!=='live-phase')return;
    if(cur){cur.classList.remove('live-current','live-fail');cur=null;}
    badgeEls.forEach(function(e){e.remove();});badgeEls=[];
    var id=ESC[d.phase]||SUB[d.subphase];if(!id)return;
    var g=document.getElementById('node-'+id);if(!g)return;
    var esc=!!ESC[d.phase];
    g.classList.add('live-current');if(esc)g.classList.add('live-fail');
    cur=g;
    try{
      var svg=g.ownerSVGElement,bb=g.getBBox();
      var color=esc?'#ef4444':'#22c55e';
      var label=esc?'⚠ 升级':'▶ 当前';
      var r=document.createElementNS('http://www.w3.org/2000/svg','rect');
      r.setAttribute('x',bb.x+bb.width/2-36);r.setAttribute('y',bb.y-28);
      r.setAttribute('width',72);r.setAttribute('height',20);r.setAttribute('rx',10);
      r.setAttribute('fill',color);
      var t=document.createElementNS('http://www.w3.org/2000/svg','text');
      t.setAttribute('x',bb.x+bb.width/2);t.setAttribute('y',bb.y-14);
      t.setAttribute('text-anchor','middle');
      t.setAttribute('style','font:700 12px sans-serif;fill:#fff');
      t.textContent=label;
      svg.appendChild(r);svg.appendChild(t);badgeEls=[r,t];
    }catch(e){}
  });
  window.addEventListener('load',function(){
    if(window.parent!==window)window.parent.postMessage({source:'md-flow-agent',type:'ready'},'*');
  });
})();
</script>"""


# /api/gromacs 全扫 141 run 要 ~4s,页面 3s 一刷;短 TTL 缓存防扫描堆积
_GMX_CACHE = {'ts': 0.0, 'data': None}
_GMX_CACHE_LOCK = threading.Lock()
_GMX_CACHE_TTL = 5.0


def _gromacs_runs_cached():
    now = time.time()
    with _GMX_CACHE_LOCK:
        if _GMX_CACHE['data'] is not None and now - _GMX_CACHE['ts'] < _GMX_CACHE_TTL:
            return _GMX_CACHE['data']
        data = scan_gromacs_runs()
        _GMX_CACHE['ts'] = time.time()
        _GMX_CACHE['data'] = data
        return data


# ===== 云端智能体模式(2026-09-18):benchwork 作为云端 UI =====
# 脑子在 ECS(对话/记忆/进化),本机只是 UI + 本地文件执行器(写需 UI 批准)。
# 与 mdagent-client 走同一 API;token 存 dashboard/cloud_client.json(600),任何端点不回显。
import hashlib, ssl, collections
import urllib.request as _ureq
import urllib.error as _uerr
import http.client as _httpclient
from pathlib import Path as _Path

CLOUD_CFG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cloud_client.json')
CLOUD_DEFAULT_SERVER = 'https://47.94.209.90/mdagent'
CLOUD_CERT_SHA256 = ('72:AF:BD:99:C6:57:16:D4:C9:F3:58:FA:78:44:AB:E9:'
                     'C7:2C:D5:B9:7E:13:FF:56:F8:83:CC:67:FB:CB:44:C2')
CLOUD_MAX_FILE = 1024 * 1024


class _CloudPinnedConn(_httpclient.HTTPSConnection):
    """自签证书跳过 CA 链,真正的认证靠证书指纹 pinning(防中间人冒充云端)。"""
    def connect(self):
        super().connect()
        der = self.sock.getpeercert(binary_form=True)
        fp = ':'.join('%02X' % b for b in hashlib.sha256(der).digest())
        if fp != CLOUD_CERT_SHA256:
            raise ssl.SSLError('云端证书指纹不匹配(可能中间人): %s…' % fp[:23])


class _CloudPinnedHandler(_ureq.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_CloudPinnedConn, req, context=self._context)


_CLOUD_OPENER = _ureq.build_opener(
    _CloudPinnedHandler(context=ssl._create_unverified_context()))

_cloud_state = {
    'cfg': None,       # {'server','token','root'}
    'thread': None,    # 桥长轮询线程
    'pending': {},     # op_id -> {'path','bytes','preview','event','decision','ts'} 待批准写
    'seen': collections.OrderedDict(),  # op_id 去重(防 requeue 重放)
    'last_poll': 0.0,
    'lock': threading.Lock(),
}


def _cloud_cfg():
    with _cloud_state['lock']:
        if _cloud_state['cfg'] is not None:
            return dict(_cloud_state['cfg'])
    try:
        with open(CLOUD_CFG_FILE, encoding='utf-8') as f:
            cfg = json.load(f)
        if cfg.get('token'):
            with _cloud_state['lock']:
                _cloud_state['cfg'] = cfg
            return cfg
    except Exception:
        pass
    return None


def _cloud_save_cfg(server, token, root):
    cfg = {'server': (server or CLOUD_DEFAULT_SERVER).strip().rstrip('/'),
           'token': token.strip(), 'root': (root or '').strip() or os.getcwd()}
    fd = os.open(CLOUD_CFG_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    with _cloud_state['lock']:
        _cloud_state['cfg'] = cfg
    _cloud_start_bridge()
    return cfg


def _cloud_http(method, path, body=None, timeout=70):
    cfg = _cloud_cfg()
    if not cfg:
        raise RuntimeError('云端未配置(先在页面填 server/token)')
    data = json.dumps(body).encode() if body is not None else None
    req = _ureq.Request(cfg['server'] + path, data=data, method=method)
    req.add_header('Content-Type', 'application/json')
    req.add_header('Authorization', 'Bearer ' + cfg['token'])
    with _CLOUD_OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def _cloud_jail(rel):
    root = _Path(_cloud_cfg()['root']).resolve()
    p = (root / rel).resolve()
    try:
        p.relative_to(root)
    except ValueError:
        raise PermissionError('路径越出开放目录: %s' % rel)
    return p


def _cloud_do_op(op):
    """执行一个本地文件 op;write 进 pending 等 UI 批准(≤100s)。"""
    oid, name = op.get('id'), op.get('op')
    args = op.get('args') or {}
    with _cloud_state['lock']:
        if oid in _cloud_state['seen']:
            return {'op_id': oid, 'ok': False, 'error': '重复 op,已忽略(防重放)'}
        _cloud_state['seen'][oid] = None
        while len(_cloud_state['seen']) > 500:
            _cloud_state['seen'].popitem(last=False)
    try:
        if name == 'list':
            d = _cloud_jail(args.get('path') or '.')
            if not d.is_dir():
                raise FileNotFoundError('目录不存在: %s' % args.get('path'))
            data = {'entries': sorted('%s%s' % (p.name, '/' if p.is_dir() else '')
                                      for p in d.iterdir())[:500]}
        elif name == 'read':
            p = _cloud_jail(args.get('path') or '')
            if not p.is_file():
                raise FileNotFoundError('文件不存在: %s' % args.get('path'))
            fd = os.open(str(p), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
            with os.fdopen(fd, 'rb') as f:
                raw = f.read(CLOUD_MAX_FILE + 1)  # 流式截断,不信 st_size
            if len(raw) > CLOUD_MAX_FILE:
                raise ValueError('文件超过 1MB,不支持')
            data = {'path': str(p), 'content': raw.decode('utf-8', errors='replace')}
        elif name == 'mkdir':
            p = _cloud_jail(args.get('path') or '')
            p.mkdir(parents=True, exist_ok=True)
            data = {'created': str(p)}
        elif name == 'write':
            data = _cloud_do_write(oid, args)
        else:
            return {'op_id': oid, 'ok': False, 'error': '未知操作 ' + str(name)}
        return {'op_id': oid, 'ok': True, 'data': data}
    except Exception as ex:
        return {'op_id': oid, 'ok': False, 'error': str(ex)}


def _cloud_do_write(oid, args):
    content = str(args.get('content', ''))
    if len(content.encode('utf-8')) > CLOUD_MAX_FILE:
        raise ValueError('内容超过 1MB,不支持')
    p = _cloud_jail(args.get('path') or '')
    req = {'path': str(p), 'bytes': len(content.encode('utf-8')),
           'preview': content[:200] + ('……' if len(content) > 200 else ''),
           'event': threading.Event(), 'decision': None, 'ts': time.time()}
    with _cloud_state['lock']:
        _cloud_state['pending'][oid] = req
    try:
        req['event'].wait(100)  # 须 < 云端 CALL_TIMEOUT 110s
        if req['decision'] != 'approve':
            raise PermissionError('用户拒绝了这次写入(或 100s 内未批准)')
        p.parent.mkdir(parents=True, exist_ok=True)
        # 先不带 TRUNC 打开,回验通过再 truncate
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT, 0o644)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.truncate(0)
            f.write(content)
        return {'written': str(p), 'bytes': req['bytes']}
    finally:
        with _cloud_state['lock']:
            _cloud_state['pending'].pop(oid, None)


def _cloud_bridge_loop():
    while True:
        if not _cloud_cfg():
            time.sleep(5)
            continue
        try:
            r = _cloud_http('GET', '/v1/bridge/poll?wait=50', timeout=60)
            _cloud_state['last_poll'] = time.time()
        except Exception:
            time.sleep(3)
            continue
        op = r.get('op')
        if not op:
            continue
        result = _cloud_do_op(op)
        try:
            _cloud_http('POST', '/v1/bridge/result', result, timeout=15)
        except Exception:
            pass


def _cloud_start_bridge():
    with _cloud_state['lock']:
        t = _cloud_state['thread']
        if t and t.is_alive():
            return
        t = threading.Thread(target=_cloud_bridge_loop, daemon=True)
        _cloud_state['thread'] = t
        t.start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # 2026-09-13 临诊:来客登记(路径+UA)落 /tmp/web_monitor_access.log,
        # 排查"用户打不开但本机正常"类通路问题;稳定后可撤。
        # F3(2026-09-19): 只记 path 剥 query——self.path 原文会把首访
        # ?token=<令牌> 写进全局可读日志(探测实证千余行泄漏);>50MB 单档轮转;
        # 新建文件 0600(历史文件已脱敏+收紧)。
        try:
            _log = "/tmp/web_monitor_access.log"
            try:
                if os.path.getsize(_log) > 50 * 1024 * 1024:
                    os.replace(_log, _log + ".1")
            except OSError:
                pass
            _fd = os.open(_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(_fd, "a", encoding="utf-8") as _lf:
                _lf.write("%s %s %s | UA=%s\n" % (
                    __import__("time").strftime("%m-%d %H:%M:%S"),
                    self.command, urlparse(self.path).path,
                    (self.headers.get("User-Agent") or "?")[:120]
                    if self.headers else "?"))
        except Exception:
            pass

    def _json_response(self, data, status=200):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        # S4: no wildcard CORS — dashboard is same-origin; internal state stays
        # unreadable cross-origin.
        self.end_headers()
        self.wfile.write(json.dumps(_sanitize(data), ensure_ascii=False).encode('utf-8'))

    def _auto_approve_response(self, data, status=200):
        # 例外:本机开关,允许 file:// 打开的 workbench 跨域读写
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        self.wfile.write(json.dumps(_sanitize(data), ensure_ascii=False).encode('utf-8'))

    def do_OPTIONS(self):
        if not self._auth_gate():
            return
        path = urlparse(self.path).path
        if path == '/api/auto-approve':
            self._auto_approve_response({})
        elif path == '/api/goal_interval':
            # dsh 前端(3091) dock 控件的 CORS 预检: 浏览器 JSON POST 必经, 缺它点击全被拦
            origin = self.headers.get('Origin') or ''
            onet = urlparse(origin).netloc if origin else ''
            if origin and onet.endswith(':3091') and (onet.startswith('127.0.0.1') or onet.startswith('localhost')):
                self.send_response(204)
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Access-Control-Allow-Methods', 'GET, POST')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                self.send_header('Access-Control-Max-Age', '600')
                self.end_headers()
            else:
                self.send_response(404); self.end_headers()
        else:
            self.send_response(404); self.end_headers()

    def _origin_allowed(self):
        """drive-by 防线:ACAO:* 是为 file:// workbench 开的,不能顺便让任意网页跨域
        翻转自动审批开关。放行:无 Origin(curl/同源旧浏览器)、null(file://)、
        或与请求 Host 同源(看板自身页面)。DNS 重绑定因 Host 不符同样被挡。"""
        origin = self.headers.get('Origin')
        if not origin or origin == 'null':
            return True
        return urlparse(origin).netloc == self.headers.get('Host', '')

    def _auth_gate(self):
        """外网暴露前置门禁(2026-09-15, ECS 反代方案): 设了 MD_BOARD_TOKEN 才启用——
        不设则保持本机零配置用法。三种合法凭证: Cookie(浏览器一次种入) /
        Authorization: Bearer(API 脚本) / ?token=(首访或 curl)。
        页面请求带对 token → 302 种 Cookie 跳无参 URL(地址栏不留令牌, 后续 XHR 自动带);
        不设 localhost 豁免——frp 反代的外部流量在本机看也是 127.0.0.1。"""
        tok = (os.environ.get('MD_BOARD_TOKEN') or '').strip()
        if not tok:
            return True
        parsed = urlparse(self.path)
        cookie = self.headers.get('Cookie') or ''
        if ('md_board_token=' + tok) in cookie:
            return True
        if (self.headers.get('Authorization') or '') == 'Bearer ' + tok:
            return True
        qs = parse_qs(parsed.query)
        if qs.get('token', [''])[0] == tok:
            if parsed.path.startswith('/api/'):
                return True
            self.send_response(302)
            self.send_header('Set-Cookie',
                             'md_board_token=%s; Path=/; HttpOnly; SameSite=Lax' % tok)
            self.send_header('Location', parsed.path or '/')
            self.end_headers()
            return False
        if parsed.path.startswith('/api/'):
            self._json_response({'error': 'unauthorized: 需要 token'}, 401)
        else:
            body = ('<!doctype html><meta charset="utf-8"><title>需要访问令牌</title>'
                    '<body style="font-family:sans-serif;max-width:480px;margin:80px auto">'
                    '<h3>MD 看板 · 需要访问令牌</h3>'
                    '<p>在 URL 后加 <code>?token=你的令牌</code> 访问一次即可'
                    '(浏览器种 Cookie 记住, 之后不用再带)。</p></body>').encode('utf-8')
            self.send_response(401)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(body)
        return False

    def do_POST(self):
        if not self._auth_gate():
            return
        parsed = urlparse(self.path)
        if parsed.path == '/api/auto-approve':
            if not self._origin_allowed():
                self._auto_approve_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                enabled = body.get('enabled') is True
            except Exception:
                self._auto_approve_response({'error': 'bad body, want {"enabled": true|false}'}, 400)
                return
            _write_auto_approve(enabled)
            self._auto_approve_response({'enabled': enabled})
            return
        if parsed.path == '/api/goal_interval':
            # dsh 前端(3091)专用放行: 仅此路由, 仅本机 3091 源(客户端插件用)
            origin = self.headers.get('Origin') or ''
            onet = urlparse(origin).netloc if origin else ''
            dsh_gui = onet.endswith(':3091') and (onet.startswith('127.0.0.1') or onet.startswith('localhost') or onet.startswith('['))
            if not self._origin_allowed() and not dsh_gui:
                self._json_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                ms = _write_goal_interval(body.get('ms'))
                out = {'ok': True, 'ms': ms, 'note': '已写入, 插件下轮生效(免重启)'}
                code = 200
            except Exception as e:
                out = {'error': 'bad request: %s' % e}
                code = 400
            payload = json.dumps(out).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            if dsh_gui:
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.end_headers()
            self.wfile.write(payload)
            return
        if parsed.path == '/api/gate_resolve':
            if not self._origin_allowed():
                self._json_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                ref = str(body.get('ref') or '').strip()
                if not ref or len(ref) > 160:
                    raise ValueError('ref required (1-160 chars)')
                _append_gate_resolve(ref, body.get('by'), body.get('note'))
            except Exception as e:
                self._json_response({'error': 'bad request: %s' % e}, 400)
                return
            self._json_response({'ok': True, 'queued': ref,
                                 'note': '已入收件箱, 编排器下个 tick 落账(≤30s)'})
            return
        if parsed.path == '/api/exec_gate_resolve':
            if not self._origin_allowed():
                self._json_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                ok, msg = _resolve_exec_gate(body.get('id'), body.get('decision'))
            except Exception as e:
                self._json_response({'error': 'bad request: %s' % e}, 400)
                return
            if not ok:
                self._json_response({'error': msg}, 400)
                return
            _gate_wake(body.get('id'), body.get('decision'))
            self._json_response({'ok': True, 'id': body.get('id'),
                                 'decision': body.get('decision'),
                                 'note': '已裁决并自动通知会话重发(批准一次性)'})
            return
        if parsed.path == '/api/behavior_strategy_revoke':
            if not self._origin_allowed():
                self._json_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                ok, msg = _bstrat().revoke(body.get('sid'), by='dashboard-kkk')
            except Exception as e:
                self._json_response({'error': 'bad request: %s' % e}, 400)
                return
            if not ok:
                self._json_response({'error': msg}, 400)
                return
            self._json_response({'ok': True, 'sid': body.get('sid'),
                                 'note': '已翻案:策略撤下,该信号类永久回到人工闸'})
            return
        if parsed.path == '/api/cloud/config':
            if not self._origin_allowed():
                self._json_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                token = str(body.get('token') or '').strip()
                old = _cloud_cfg()
                if not token and old:
                    token = old['token']  # 只改 root/server 时不必重填 token
                if not token.startswith('mda_'):
                    raise ValueError('token 缺失或格式不对(mda_ 开头)')
                cfg = _cloud_save_cfg(str(body.get('server') or ''),
                                      token, str(body.get('root') or ''))
            except Exception as e:
                self._json_response({'error': 'bad request: %s' % e}, 400)
                return
            self._json_response({'ok': True, 'server': cfg['server'],
                                 'root': cfg['root'], 'note': 'token 已保存(600),不回显'})
            return
        if parsed.path == '/api/cloud/login':
            # 账号密码登录云端,token 落 cloud_client.json(页面不再手贴密钥)
            if not self._origin_allowed():
                self._json_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                old = _cloud_cfg() or {}
                server = (str(body.get('server') or '') or old.get('server')
                          or CLOUD_DEFAULT_SERVER).strip().rstrip('/')
                payload = json.dumps({'username': str(body.get('username') or ''),
                                      'password': str(body.get('password') or '')}).encode()
                req = _ureq.Request(server + '/v1/login', data=payload, method='POST')
                req.add_header('Content-Type', 'application/json')
                try:
                    with _CLOUD_OPENER.open(req, timeout=20) as r:
                        j = json.loads(r.read().decode('utf-8'))
                except _uerr.HTTPError as ex:
                    self._json_response(json.loads(ex.read().decode('utf-8', 'replace')
                                                   or '{"detail":"云端错误"}'), ex.code)
                    return
                if j.get('token'):
                    cfg = _cloud_save_cfg(server, j['token'],
                                          old.get('root') or os.getcwd())
                    self._json_response({'username': j.get('username'),
                                         'server': cfg['server'],
                                         'root': cfg['root']})
                else:
                    self._json_response({'detail': j.get('detail') or 'login failed'}, 401)
            except Exception as e:
                self._json_response({'error': 'bad request: %s' % e}, 400)
            return
        if parsed.path == '/api/cloud/chat':
            if not self._origin_allowed():
                self._json_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                project = str(body.get('project') or 'default').strip()[:64]
                message = str(body.get('message') or '').strip()
                if not message or len(message) > 32000:
                    raise ValueError('message 为空或过长(>32K)')
                r = _cloud_http('POST', '/v1/chat',
                                {'project': project, 'message': message}, timeout=20)
            except _uerr.HTTPError as ex:
                self._json_response(json.loads(ex.read().decode('utf-8', 'replace')
                                               or '{"detail":"云端错误"}'),
                                    ex.code)
                return
            except Exception as e:
                self._json_response({'error': str(e)}, 502)
                return
            self._json_response(r, 202)
            return
        if parsed.path == '/api/cloud/write_resolve':
            if not self._origin_allowed():
                self._json_response({'error': 'origin not allowed'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}')
                oid = str(body.get('op_id') or '')
                decision = 'approve' if body.get('decision') == 'approve' else 'deny'
                with _cloud_state['lock']:
                    req = _cloud_state['pending'].get(oid)
                if not req:
                    self._json_response({'error': '无此待批项(可能已超时)'}, 404)
                    return
                req['decision'] = decision
                req['event'].set()
            except Exception as e:
                self._json_response({'error': 'bad request: %s' % e}, 400)
                return
            self._json_response({'ok': True, 'op_id': oid, 'decision': decision})
            return
        self._json_response({'error': 'not found'}, 404)

    def do_GET(self):
        if not self._auth_gate():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == '/api/auto-approve':
            self._auto_approve_response({'enabled': _read_auto_approve()})
            return

        if path == '/api/goal_interval':
            origin = self.headers.get('Origin') or ''
            onet = urlparse(origin).netloc if origin else ''
            allow = origin and onet.endswith(':3091') and (onet.startswith('127.0.0.1') or onet.startswith('localhost'))
            payload = json.dumps({'ms': _read_goal_interval()}).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            if allow:
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == '/api/exec_gate':
            self._json_response({'items': _list_exec_gate(),
                                 'pending': sum(1 for i in _list_exec_gate()
                                                if not i.get('resolution'))})
            return

        # 重发免重复弹窗(2026-09-20): dsh-md-ops-gate 在弹窗前查这里——
        # 该 cmd 若有人工批准且未消费的闸卡,放行去 kit 闸(kit 侧哈希绑定才是真闸)
        if path == '/api/exec_gate_lookup':
            cmd = (qs.get('cmd', [''])[0] or '')[:2000]
            approved = False
            try:
                for n in sorted(os.listdir(EXEC_GATE_DIR)):
                    if not n.endswith('.json') or n.endswith('.decision.json'):
                        continue
                    try:
                        with open(os.path.join(EXEC_GATE_DIR, n)) as f:
                            req = json.load(f)
                    except Exception:
                        continue
                    if req.get('cmd') != cmd:
                        continue
                    gid = n[:-5]
                    dp = os.path.join(EXEC_GATE_DIR, gid + '.decision.json')
                    cp = os.path.join(EXEC_GATE_DIR, gid + '.decision.consumed')
                    if os.path.exists(dp) and not os.path.exists(cp):
                        try:
                            with open(dp) as f:
                                approved = json.load(f).get('decision') == 'approve'
                        except Exception:
                            approved = False
                    break
            except OSError:
                pass
            self._json_response({'approved_unconsumed': approved})
            return

        if path == '/api/behavior_strategies':
            # 周报复核视图:自动蒸馏的行为策略全量(active/reverted/revoked)
            try:
                self._json_response(_bstrat().list_all())
            except Exception as e:
                self._json_response({'error': 'bstrat unavailable: %s' % e}, 500)
            return

        if path in ('/cloud', '/cloud.html'):
            pg = os.path.join(os.path.dirname(__file__), 'cloud_chat.html')
            if os.path.exists(pg):
                with open(pg, encoding='utf-8') as f:
                    html = _apply_theme(f.read(), self.headers.get('Cookie', ''))
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
                self.end_headers()
                self.wfile.write(html.encode('utf-8'))
            else:
                self._json_response({'error': 'cloud_chat.html not found'}, 404)
            return

        if path == '/api/cloud/config':
            cfg = _cloud_cfg()
            self._json_response({
                'configured': bool(cfg),
                'server': (cfg or {}).get('server', CLOUD_DEFAULT_SERVER),
                'root': (cfg or {}).get('root', os.getcwd()),
                'online': (time.time() - _cloud_state['last_poll']) < 70})
            return

        if path == '/api/cloud/conversations':
            try:
                self._json_response(_cloud_http('GET', '/v1/conversations', timeout=15))
            except Exception as e:
                self._json_response({'detail': str(e)}, 502)
            return

        if path == '/api/cloud/history':
            nm = qs.get('name', ['default'])[0]
            if not re.fullmatch(r'[^/\\\s]{1,64}', nm):
                self._json_response({'detail': 'bad name'}, 400)
                return
            try:
                turns = int(qs.get('turns', ['50'])[0])
            except ValueError:
                turns = 50
            try:
                self._json_response(_cloud_http(
                    'GET', '/v1/conversations/%s?turns=%d' % (nm, turns), timeout=15))
            except Exception as e:
                self._json_response({'detail': str(e)}, 502)
            return

        if path == '/api/cloud/job':
            jid = qs.get('id', [''])[0]
            if not re.fullmatch(r'[0-9a-zA-Z_-]{1,64}', jid):
                self._json_response({'error': 'bad job id'}, 400)
                return
            try:
                self._json_response(_cloud_http('GET', '/v1/jobs/' + jid, timeout=15))
            except _uerr.HTTPError as ex:
                self._json_response(json.loads(ex.read().decode('utf-8', 'replace')
                                               or '{"detail":"云端错误"}'), ex.code)
            except Exception as e:
                self._json_response({'error': str(e)}, 502)
            return

        if path == '/api/cloud/usage':
            try:
                u = _cloud_http('GET', '/v1/usage', timeout=15)
                s = _cloud_http('GET', '/v1/bridge/status', timeout=15)
                u['bridge_online'] = s.get('online')
                self._json_response(u)
            except _uerr.HTTPError as ex:
                self._json_response(json.loads(ex.read().decode('utf-8', 'replace')
                                               or '{"detail":"云端错误"}'), ex.code)
            except Exception as e:
                self._json_response({'error': str(e)}, 502)
            return

        if path == '/api/cloud/pending_writes':
            with _cloud_state['lock']:
                items = [{'op_id': k, 'path': v['path'], 'bytes': v['bytes'],
                          'preview': v['preview'], 'ts': v['ts']}
                         for k, v in _cloud_state['pending'].items()]
            self._json_response({'items': items})
            return

        if path in ('/workbench', '/workbench.html'):
            wb = os.path.join(os.path.dirname(__file__), 'workbench.html')
            if os.path.exists(wb):
                with open(wb, encoding='utf-8') as f:
                    html = _apply_theme(f.read(), self.headers.get('Cookie', ''))
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
                self.end_headers()
                self.wfile.write(html.encode('utf-8'))
            else:
                self._json_response({'error': 'workbench.html not found'}, 404)
            return

        # 静态说明页:/pages/<name>.html(仅限 pages 目录下的 .html,防路径穿越)
        if path.startswith('/pages/'):
            name = path[len('/pages/'):]
            if re.fullmatch(r'[A-Za-z0-9_-]+\.html', name):
                fp = os.path.join(os.path.dirname(__file__), 'pages', name)
                if os.path.exists(fp):
                    with open(fp, encoding='utf-8') as f:
                        html = f.read()
                    # flow-agent/flow-decision 实时相位联动:注入监听脚本(服务端注入,archify 重渲染不丢)
                    if name == 'flow-agent.html' and '</body>' in html:
                        html = html.replace('</body>', _FLOW_AGENT_LIVE_SCRIPT + '</body>', 1)
                    elif name == 'flow-decision.html' and '</body>' in html:
                        html = html.replace('</body>', _FLOW_DECISION_LIVE_SCRIPT + '</body>', 1)
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
                    self.end_headers()
                    self.wfile.write(html.encode('utf-8'))
                else:
                    self._json_response({'error': 'page not found'}, 404)
            else:
                self._json_response({'error': 'invalid page name'}, 400)
            return

        if path == '/api/tasks':
            self._json_response(_cached('tasks', scan_tasks))
            return

        if path == '/api/gromacs':
            self._json_response({'runs': _gromacs_runs_cached()})
            return

        if path == '/api/gromacs_detail':
            qs = parse_qs(urlparse(self.path).query)
            det = gmx_run_detail((qs.get('dir') or [''])[0])
            if det is None:
                self._json_response({'error': 'run 不存在或不在监控根内'}, 404)
            else:
                self._json_response(det)
            return

        if path == '/api/graph':
            self._json_response(_cached('graph', build_graph))
            return

        if path == '/api/knowledge_cards':
            self._json_response(_cached('cards', build_knowledge_cards))
            return

        if path == '/api/evolution_metrics':
            self._json_response(_cached('evolution', build_evolution_metrics))
            return
        if path == '/api/proposals_pending':
            import json as _j2, os as _os2, glob as _g2
            MEM2 = '/home/kkk/bak1/Students/Master/2025-PJM/AI-MD/mdsim-data/memory'
            _done2 = set()
            try:
                for _l in open(MEM2 + '/LEDGER.jsonl', encoding='utf-8'):
                    try:
                        _e = _j2.loads(_l)
                        if _e.get('result') in ('APPLIED','AUTO_APPLIED','REJECTED','ROLLED_BACK'):
                            _done2.add(_e.get('slug'))
                    except ValueError:
                        pass
            except OSError:
                pass
            _out2 = []
            for _d in sorted(_g2.glob(MEM2 + '/proposals/*')):
                if not _os2.isdir(_d) or _os2.basename(_d) in _done2:
                    continue
                _item = {'slug': _os2.basename(_d)}
                try:
                    _m = _j2.loads(open(_os2.join(_d, 'meta.json'), encoding='utf-8').read())
                    _item['class'] = _m.get('class'); _item['tier'] = _m.get('tier')
                except Exception:
                    pass
                try:
                    _item['summary'] = open(_os2.join(_d, 'proposal.md'),
                                            encoding='utf-8').read()[:200]
                except OSError:
                    _item['summary'] = ''
                _out2.append(_item)
            _b = _j2.dumps(_out2, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(_b)))
            self.end_headers()
            self.wfile.write(_b)
            return
        if path == '/api/evolution_distill':
            import json as _j, os as _os, time as _t
            # 2026-10-08 修复: 旧机 /home/kkk 硬编码 → 本机配置派生(BASE=md_config local_base)
            KIT = BASE
            MEM = paths.memory_dir()
            out = {'strategies': [], 'ledger_tail': [], 'heartbeat_age_sec': None,
                   'pending_proposals': 0}
            try:
                db = _j.load(open(KIT + '/.v3.3_strategy_db.json', encoding='utf-8'))
                for k, v in sorted(db.get('strategies', {}).items()):
                    out['strategies'].append({
                        'key': k, 'name': v.get('name'), 'desc': (v.get('desc') or '')[:80],
                        'for': v.get('for', []), 'uses': v.get('uses', 0),
                        'win': v.get('success_rate'),
                        'distilled': bool(v.get('distilled_from')),
                        'battles': v.get('battle_records', [])[:2]})
            except Exception as e:
                out['strategies_error'] = str(e)
            try:
                lines = open(MEM + '/LEDGER.jsonl', encoding='utf-8').readlines()[-8:]
                for l in lines:
                    try:
                        d = _j.loads(l)
                        out['ledger_tail'].append({'slug': d.get('slug'),
                            'result': d.get('result'), 'ts': d.get('ts')})
                    except ValueError:
                        pass
            except OSError:
                pass
            try:
                age = _t.time() - _os.path.getmtime(MEM + '/scenarios.json')
                out['heartbeat_age_sec'] = int(age)
            except OSError:
                pass
            try:
                import glob as _g
                _done = set()
                try:
                    for _l in open(MEM + '/LEDGER.jsonl', encoding='utf-8'):
                        try:
                            _e = _j.loads(_l)
                            if _e.get('result') in ('APPLIED','AUTO_APPLIED','REJECTED','ROLLED_BACK'):
                                _done.add(_e.get('slug'))
                        except ValueError:
                            pass
                except OSError:
                    pass
                out['pending_proposals'] = sum(
                    1 for d in _g.glob(MEM + '/proposals/*')
                    if _os.path.isdir(d)
                    and _os.path.basename(d) not in _done)  # 真待审=无终局判决(2026-10-07 修正)
            except Exception:
                pass
            body = _j.dumps(out, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return


        if path == '/api/trajectory':
            self._json_response(_cached('traj:%s:%s' % (qs.get('task', [''])[0], qs.get('session', [''])[0]),
                lambda: build_trajectory(
                    task=qs.get('task', [''])[0] or None,
                    session=qs.get('session', [''])[0] or None)))
            return

        if path == '/api/traj_cases':
            self._json_response(_cached('traj_cases', _traj_scan_cases, ttl=3))
            return

        if path == '/api/traj_index':
            sp = _traj_safe_path(qs.get('case', [''])[0], qs.get('file', [''])[0])
            if not sp:
                self._json_response({'error': 'invalid case/file'}, 400)
                return
            try:
                idx = _traj_index(sp)
                case_dir = os.path.dirname(sp)
                if idx.get('fmt') == 'xyz':
                    elements = {str(v): k for k, v in
                                (idx.get('sym2type') or {}).items()}
                else:
                    elements = _traj_type_elements(case_dir)
                self._json_response({'frames': idx['frames'],
                                     'elements': elements,
                                     'thermo': _traj_thermo(case_dir),
                                     'species_ts': _species_series(sp, idx, case_dir),
                                     'size': idx['size'], 'mtime': idx['mtime']})
            except (OSError, ValueError) as ex:
                self._json_response({'error': str(ex)}, 500)
            return

        if path == '/api/traj_frame':
            sp = _traj_safe_path(qs.get('case', [''])[0], qs.get('file', [''])[0])
            if not sp:
                self._json_response({'error': 'invalid case/file'}, 400)
                return
            try:
                i = int(qs.get('i', ['-1'])[0])
                idx = _traj_index(sp)
                if i < 0 or i >= len(idx['frames']):
                    self._json_response({'error': 'frame index out of range'}, 400)
                    return
                fr = _traj_frame(sp, i, idx['frames'])
                if qs.get('bonds', ['1'])[0] != '0':
                    case_dir = os.path.dirname(sp)
                    bo = None
                    if 'bo' in qs:
                        try:
                            bo = float(qs['bo'][0])
                        except ValueError:
                            bo = None
                    drad = None
                    if 'drad' in qs:
                        try:
                            drad = max(0.8, min(2.0, float(qs['drad'][0])))
                        except ValueError:
                            drad = None
                    fr = _frame_bonds_rows(sp, i, idx, case_dir,
                                           qs.get('bondsrc', ['auto'])[0], bo, drad)
                    if 'bonds' in fr:
                        sc = _frame_species(fr, _traj_type_elements(case_dir))
                        if sc:
                            fr['species'] = sc
                self._json_response(fr)
            except (OSError, ValueError) as ex:
                self._json_response({'error': str(ex)}, 500)
            return

        if path == '/api/traj_select':
            sp = _traj_safe_path(qs.get('case', [''])[0], qs.get('file', [''])[0])
            if not sp:
                self._json_response({'error': 'invalid case/file'}, 400)
                return
            try:
                i = int(qs.get('i', ['-1'])[0])
                expr = qs.get('expr', [''])[0]
                if not expr:
                    self._json_response({'error': 'empty expr'}, 400)
                    return
                idx = _traj_index(sp)
                if i < 0 or i >= len(idx['frames']):
                    self._json_response({'error': 'frame index out of range'}, 400)
                    return
                case_dir = os.path.dirname(sp)
                fr = _frame_bonds_rows(sp, i, idx, case_dir)
                mask = _traj_select(fr, _traj_type_elements(case_dir), expr)
                self._json_response({'count': sum(mask), 'mask': mask})
            except (OSError, ValueError, SyntaxError) as ex:
                self._json_response({'error': str(ex)}, 400)
            return

        if path == '/api/traj_rdf':
            sp = _traj_safe_path(qs.get('case', [''])[0], qs.get('file', [''])[0])
            if not sp:
                self._json_response({'error': 'invalid case/file'}, 400)
                return
            try:
                i = int(qs.get('i', ['-1'])[0])
                idx = _traj_index(sp)
                if i < 0 or i >= len(idx['frames']):
                    self._json_response({'error': 'frame index out of range'}, 400)
                    return
                pair = None
                pv = qs.get('pair', [''])[0]
                if pv and '-' in pv:
                    pair = tuple(pv.split('-', 1))
                nbins = min(1000, max(20, int(qs.get('bins', ['200'])[0])))
                rmax = float(qs['rmax'][0]) if 'rmax' in qs else None
                fr = _traj_frame(sp, i, idx['frames'])
                out = _frame_rdf((sp, i, idx['size'], idx['mtime']), fr,
                                 _traj_type_elements(os.path.dirname(sp)),
                                 pair=pair, nbins=nbins, rmax=rmax)
                self._json_response(out)
            except (OSError, ValueError) as ex:
                self._json_response({'error': str(ex)}, 400)
            return

        if path == '/api/traj_bondhist':
            sp = _traj_safe_path(qs.get('case', [''])[0], qs.get('file', [''])[0])
            if not sp:
                self._json_response({'error': 'invalid case/file'}, 400)
                return
            try:
                i = int(qs.get('i', ['-1'])[0])
                idx = _traj_index(sp)
                if i < 0 or i >= len(idx['frames']):
                    self._json_response({'error': 'frame index out of range'}, 400)
                    return
                case_dir = os.path.dirname(sp)
                fr = _frame_bonds_rows(sp, i, idx, case_dir)
                if 'bonds' not in fr:
                    self._json_response({'error': 'no bonds'}, 400)
                    return
                out = _frame_bond_hists((sp, i, idx['size'], idx['mtime']), fr)
                out['src'] = fr.get('bonds_src')
                self._json_response(out)
            except (OSError, ValueError) as ex:
                self._json_response({'error': str(ex)}, 400)
            return

        if path == '/api/traj_msd':
            sp = _traj_safe_path(qs.get('case', [''])[0], qs.get('file', [''])[0])
            if not sp:
                self._json_response({'error': 'invalid case/file'}, 400)
                return
            try:
                idx = _traj_index(sp)
                self._json_response(_traj_msd(sp, idx))
            except (OSError, ValueError) as ex:
                self._json_response({'error': str(ex)}, 500)
            return

        if path == '/api/traj_cna':
            sp = _traj_safe_path(qs.get('case', [''])[0], qs.get('file', [''])[0])
            if not sp:
                self._json_response({'error': 'invalid case/file'}, 400)
                return
            try:
                i = int(qs.get('i', ['-1'])[0])
                idx = _traj_index(sp)
                if i < 0 or i >= len(idx['frames']):
                    self._json_response({'error': 'frame index out of range'}, 400)
                    return
                cutoff = float(qs.get('cutoff', ['3.2'])[0])
                cutoff = max(1.5, min(8.0, cutoff))
                fr = _traj_frame(sp, i, idx['frames'])
                out = _frame_cna((sp, i, idx['size'], idx['mtime']), fr, cutoff)
                self._json_response(out)
            except (OSError, ValueError) as ex:
                self._json_response({'error': str(ex)}, 400)
            return

        if path == '/api/traj_disp':
            sp = _traj_safe_path(qs.get('case', [''])[0], qs.get('file', [''])[0])
            if not sp:
                self._json_response({'error': 'invalid case/file'}, 400)
                return
            try:
                i = int(qs.get('i', ['-1'])[0])
                idx = _traj_index(sp)
                if i < 0 or i >= len(idx['frames']):
                    self._json_response({'error': 'frame index out of range'}, 400)
                    return
                uw = _traj_unwrap(sp, idx)
                # 原帧号 → unwrap 序列位置(fis 单调递增)
                import bisect as _bs
                k = _bs.bisect_right(uw['fis'], i) - 1
                if k < 0:
                    k = 0
                ref = uw['frames'][0]
                pos = uw['frames'][k]
                ids, vec = [], []
                for a, p in pos.items():
                    if a in ref:
                        r = ref[a]
                        ids.append(a)
                        vec.extend((p[0] - r[0], p[1] - r[1], p[2] - r[2]))
                self._json_response({'ids': ids, 'd': vec,
                                     'ref_t': uw['ts'][0], 't': uw['ts'][k]})
            except (OSError, ValueError) as ex:
                self._json_response({'error': str(ex)}, 400)
            return

        if path == '/vendor/three.min.js':
            vp = os.path.join(os.path.dirname(__file__), 'static', 'vendor', 'three.min.js')
            if os.path.exists(vp):
                with open(vp, 'rb') as f:
                    js = f.read()
                self.send_response(200)
                self.send_header('Content-Type', 'application/javascript; charset=utf-8')
                self.send_header('Content-Length', str(len(js)))
                # 版本钉死(r149)内容不变,给长缓存;与页面 no-cache 区别对待
                self.send_header('Cache-Control', 'max-age=86400')
                self.end_headers()
                self.wfile.write(js)
            else:
                self._json_response({'error': 'vendor lib missing'}, 404)
            return

        if path == '/api/theme':
            self._json_response({'theme': _effective_theme(self.headers.get('Cookie', ''))})
            return

        if path == '/api/guard_status':
            self._json_response(_cached('guard', _guard_status))
            return

        if path == '/api/status':
            task_param = qs.get('task', [''])[0]
            if task_param:
                prod_dir = _resolve_prod_dir(task_param)
                if prod_dir:
                    self._json_response(_cached('status:%s' % task_param,
                                                lambda: get_status(prod_dir=prod_dir), ttl=3))
                else:
                    self._json_response({'error': 'task not found'}, 404)
            else:
                self._json_response(_cached('status', get_status, ttl=3))
            return

        html_name = 'simple.html' if path in ('/simple', '/simple.html') else 'index.html'
        html_path = os.path.join(os.path.dirname(__file__), 'static', html_name)
        if os.path.exists(html_path):
            with open(html_path, encoding='utf-8') as f:
                html = _apply_theme(f.read(), self.headers.get('Cookie', ''))
        else:
            html = "<h1>" + html_name + " not found</h1>"
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
        self.send_header('Pragma', 'no-cache')
        self.send_header('Expires', '0')
        self.end_headers()
        self.wfile.write(html.encode('utf-8'))

if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    # S4: bind localhost by default (set WEB_HOST=0.0.0.0 to expose on a LAN).
    host = os.environ.get("WEB_HOST", "127.0.0.1")
    addr = (host, port)
    if _cloud_cfg():
        _cloud_start_bridge()  # 已配置云端:恢复桥长轮询(重启后续传)
    # 多线程:/api/gromacs 全扫要数秒,单线程会让并发的详情/状态请求排队卡死
    httpd = ThreadingHTTPServer(addr, Handler)
    httpd.daemon_threads = True
    print(f"[WEB] Dashboard at http://{host}:{port}/ (set WEB_HOST=0.0.0.0 to expose on LAN)")
    httpd.serve_forever()
