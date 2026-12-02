#!/usr/bin/env python3.11
"""trajview 对标 bench:我们的实现 vs ovito-python 真 OVITO 算法。
逐帧数值对账,全等或容差内才算过。直接跑: python3.11 test_trajview_bench.py

覆盖(随功能组扩展):
  1 距离键集合      ovito CreateBondsModifier  vs web_monitor._dist_bonds
  2 配位数逐原子    ovito CoordinationAnalysis vs 键图计数
  3 产物分子式计数  ovito ClusterAnalysis      vs web_monitor._frame_species
  4 RDF 数值        ovito CoordinationAnalysis.rdf vs /api 同源函数      (B 组)
  5 键角分布        ovito BondAngleAnalysis?   vs 键图派生               (B 组)
  6 CNA 分类计数    ovito CNA(固定截断)        vs /api/traj_cna          (C 组)
"""
import os
import sys
import math
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.dirname(HERE)
sys.path.insert(0, DASH)  # registry/paths 等 dashboard 本地模块
spec = importlib.util.spec_from_file_location("wm", os.path.join(DASH, "web_monitor.py"))
wm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wm)

import ovito  # noqa: E402
from ovito.io import import_file  # noqa: E402
from ovito.modifiers import (CreateBondsModifier, CoordinationAnalysisModifier,
                             ClusterAnalysisModifier)  # noqa: E402

CASE = os.path.join(wm.TRAJ_CASES_ROOT, 'TKGA_ANF5_pyrolysis', 'screen_C1_dopo')
TRAJ = os.path.join(CASE, 'traj.lammpstrj')
FRAME_IDX = 5  # t=25000

PASS = []
FAIL = []


def check(name, ok, detail=''):
    (PASS if ok else FAIL).append(name)
    print('  %s %s %s' % ('PASS' if ok else 'FAIL', name, detail))


def our_frame():
    idx = wm._traj_index(TRAJ)
    fr = wm._traj_frame(TRAJ, FRAME_IDX, idx['frames'])
    elems = wm._traj_type_elements(CASE)
    return fr, elems


def ovito_pipeline():
    """与我们的列序/缩放语义对齐:ovito 直接读 lammpstrj(xs 自动×box)。"""
    pipe = import_file(TRAJ)
    return pipe


def bench_dist_bonds():
    print('[1] 距离键集合')
    fr, elems = our_frame()
    our = wm._dist_bonds(('bench', FRAME_IDX, 0, 0), fr, elems)
    our_set = set()
    for k in range(0, len(our), 2):
        a, b = our[k], our[k + 1]
        our_set.add((min(a, b), max(a, b)))

    pipe = ovito_pipeline()
    from ovito.modifiers import CreateBondsModifier as CBM
    mod = CBM(mode=CBM.Mode.Pairwise)
    # 对齐我们的半径表 ×1.25
    our_rad = wm._COVALENT_RADII
    scale = 1.25
    # ovito pairwise 按粒子类型 id 给截断
    ntypes = max(fr['types'])
    for a in range(1, ntypes + 1):
        for b in range(a, ntypes + 1):
            ea, eb = elems.get(str(a)), elems.get(str(b))
            ra = our_rad.get(ea, 1.0)
            rb = our_rad.get(eb, 1.0)
            mod.set_pairwise_cutoff(a, b, (ra + rb) * scale)
    pipe.modifiers.append(mod)
    data = pipe.compute(FRAME_IDX)
    topo = data.particles.bonds.topology if data.particles.bonds is not None else []
    # ovito 键是粒子索引对;我们的行号即粒子索引(dump 行序)。但 ovito 可能按 id 排序!
    # 对齐:dump 行序 vs ovito 读入顺序——ovito 保持文件序,ids 乱序时两边行序一致。
    ov_set = set()
    for a, b in topo:
        ov_set.add((min(int(a), int(b)), max(int(a), int(b))))
    only_our = our_set - ov_set
    only_ov = ov_set - our_set
    check('距离键集合全等', our_set == ov_set,
          'our=%d ovito=%d 仅我们=%d 仅ovito=%d' % (len(our_set), len(ov_set),
                                                len(only_our), len(only_ov)))
    return our_set, ov_set, fr, elems


def _ovito_bonded_pipeline(fr, elems):
    """CreateBonds(pairwise,半径表×1.25 对齐)管线——所有键基分析的公共基准。"""
    pipe = ovito_pipeline()
    from ovito.modifiers import CreateBondsModifier as CBM
    mod = CBM(mode=CBM.Mode.Pairwise)
    our_rad = wm._COVALENT_RADII
    ntypes = max(fr['types'])
    for a in range(1, ntypes + 1):
        for b in range(a, ntypes + 1):
            ea, eb = elems.get(str(a)), elems.get(str(b))
            mod.set_pairwise_cutoff(a, b, (our_rad.get(ea, 1.0) + our_rad.get(eb, 1.0)) * 1.25)
    pipe.modifiers.append(mod)
    return pipe


def bench_coordination(fr, elems):
    print('[2] 配位数逐原子(键基)')
    our = wm._dist_bonds(('bench', FRAME_IDX, 0, 0), fr, elems)
    our_coord = [0] * fr['natoms']
    for k in range(0, len(our), 2):
        our_coord[our[k]] += 1
        our_coord[our[k + 1]] += 1
    pipe = _ovito_bonded_pipeline(fr, elems)
    data = pipe.compute(FRAME_IDX)
    # ovito 键拓扑逐原子计数(键集合已证全等,这等价于 GUI 键基配位分析)
    ov_coord = [0] * data.particles.count
    for a, b in data.particles.bonds.topology:
        ov_coord[int(a)] += 1
        ov_coord[int(b)] += 1
    diff = sum(1 for a, b in zip(our_coord, ov_coord) if a != b)
    check('配位数逐原子相等', diff == 0, '不一致原子数=%d/%d' % (diff, fr['natoms']))


def bench_species(fr, elems):
    print('[3] 产物分子式计数')
    our = wm._dist_bonds(('bench', FRAME_IDX, 0, 0), fr, elems)
    fr2 = dict(fr)
    fr2['bonds'] = our
    our_sp = dict(wm._frame_species(fr2, elems) or [])
    # 全量(不只 top12):重算一次不截断
    n = fr['natoms']
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for k in range(0, len(our), 2):
        ra, rb = find(our[k]), find(our[k + 1])
        if ra != rb:
            parent[ra] = rb
    comp = {}
    for i in range(n):
        comp.setdefault(find(i), []).append(i)
    our_full = {}
    for mem in comp.values():
        cnt = {}
        for i in mem:
            e = elems.get(str(fr['types'][i]), 'T%d' % fr['types'][i])
            cnt[e] = cnt.get(e, 0) + 1
        f = wm._hill_formula(cnt)
        our_full[f] = our_full.get(f, 0) + 1

    pipe = _ovito_bonded_pipeline(fr, elems)
    # 真 OVITO 聚类算法:键基邻居模式
    pipe.modifiers.append(ClusterAnalysisModifier(
        neighbor_mode=ClusterAnalysisModifier.NeighborMode.Bonding,
        sort_by_size=True))
    data = pipe.compute(FRAME_IDX)
    clust = list(data.particles['Cluster'])
    ptypes = list(data.particles['Particle Type'])
    comp2 = {}
    for i, c in enumerate(clust):
        comp2.setdefault(int(c), []).append(i)
    ov_full = {}
    for mem in comp2.values():
        cnt = {}
        for i in mem:
            e = elems.get(str(ptypes[i]), 'T%d' % ptypes[i])
            cnt[e] = cnt.get(e, 0) + 1
        f = wm._hill_formula(cnt)
        ov_full[f] = ov_full.get(f, 0) + 1
    check('产物分子式计数全等', our_full == ov_full,
          '我们 %d 种 vs ovito %d 种' % (len(our_full), len(ov_full)))
    if our_full != ov_full:
        for f in sorted(set(our_full) | set(ov_full)):
            if our_full.get(f) != ov_full.get(f):
                print('    差:', f, our_full.get(f), ov_full.get(f))


def bench_rdf(fr, elems):
    """[4] RDF:ovito CoordinationAnalysis(partial,200bin,cut10) vs _frame_rdf,
    21 个元素对部分 RDF 全部逐 bin 容差 1e-6。"""
    print('[4] RDF 数值(21 部分对)')
    import numpy as np
    from ovito.modifiers import CoordinationAnalysisModifier as CAM
    pipe = ovito_pipeline()
    pipe.modifiers.append(CAM(cutoff=10.0, number_of_bins=200, partial=True))
    data = pipe.compute(FRAME_IDX)
    t = data.tables['coordination-rdf'].xy()
    types_sorted = sorted(int(k) for k in elems)
    pairs = []
    for ai, a in enumerate(types_sorted):
        for b in types_sorted[ai:]:
            pairs.append((elems[str(a)], elems[str(b)]))
    worst, worstp = 0.0, None
    for ci, pair in enumerate(pairs, start=1):
        our = wm._frame_rdf(('bench', FRAME_IDX, 0, 0), fr, elems,
                            pair=pair, nbins=200, rmax=10.0)
        d = float(np.abs(np.array(our['g']) - np.asarray(t[:, ci], float)).max())
        if d > worst:
            worst, worstp = d, pair
    check('RDF 21 对全等(容差1e-6)', worst < 1e-6,
          '最差 %s max|Δ|=%.2e' % (worstp, worst))


def bench_bond_hists(fr, elems):
    """[5] 键长/键角分布:ovito 键拓扑 + 位置重算同样直方图,bin 计数全等。"""
    print('[5] 键长/键角分布')
    our_bonds = wm._dist_bonds(('bench', FRAME_IDX, 0, 0), fr, elems)
    fr2 = dict(fr)
    fr2['bonds'] = our_bonds
    our = wm._frame_bond_hists(('bench', FRAME_IDX, 0, 0), fr2)
    # ovito 侧:同一管线键拓扑(已证与 _dist_bonds 全等)+ ovito 读入位置重算
    pipe = _ovito_bonded_pipeline(fr, elems)
    data = pipe.compute(FRAME_IDX)
    import numpy as np
    pos = np.asarray(data.particles['Position'])
    topo = data.particles.bonds.topology
    box = fr['box']
    L = [box[d][1] - box[d][0] for d in range(3)]
    nlb, nab = 150, 90
    lh = [0] * nlb
    ah = [0] * nab
    adj = {}
    for a, b in topo:
        a, b = int(a), int(b)
        dv = pos[b] - pos[a]
        for d in range(3):
            dv[d] -= round(dv[d] / L[d]) * L[d]
        r = float(np.sqrt((dv ** 2).sum()))
        bi = int(r / 0.02)
        if 0 <= bi < nlb:
            lh[bi] += 1
        adj.setdefault(a, []).append(dv)
        adj.setdefault(b, []).append(-dv)
    for vs in adj.values():
        for u in range(len(vs)):
            for v in range(u + 1, len(vs)):
                va, vb = vs[u], vs[v]
                la = float(np.sqrt((va ** 2).sum()))
                lb = float(np.sqrt((vb ** 2).sum()))
                if la < 1e-9 or lb < 1e-9:
                    continue
                cosv = max(-1.0, min(1.0, float(np.dot(va, vb)) / (la * lb)))
                ang = math.degrees(math.acos(cosv))
                ah[min(nab - 1, int(ang / 2.0))] += 1
    check('键长直方图全等', our['len_h'] == lh,
          'our Σ=%d ov Σ=%d' % (sum(our['len_h']), sum(lh)))
    check('键角直方图全等', our['ang_h'] == ah,
          'our Σ=%d ov Σ=%d' % (sum(our['ang_h']), sum(ah)))


def bench_cna(fr, elems):
    """[6] CNA 固定截断(3.2Å):真实 case 逐原子对齐 ovito + 合成晶格健全性。"""
    print('[6] CNA 分类(固定截断)')
    import numpy as np
    import itertools
    from ovito.modifiers import CommonNeighborAnalysisModifier as CNA
    our = wm._frame_cna(('bench', FRAME_IDX, 0, 0), fr, 3.2)
    pipe = ovito_pipeline()
    pipe.modifiers.append(CNA(mode=CNA.Mode.FixedCutoff, cutoff=3.2))
    data = pipe.compute(FRAME_IDX)
    ov = np.asarray(data.particles['Structure Type'])
    diff = int(np.count_nonzero(ov != np.array(our['cna'])))
    check('CNA 逐原子相等(真实case)', diff == 0,
          'diff=%d/%d our=%s' % (diff, fr['natoms'], our['counts']))

    def mk(xyz, box):
        n = len(xyz) // 3
        return {'natoms': n, 'xyz': xyz, 'types': [1] * n, 'box': box,
                'ids': list(range(1, n + 1)), 't': 0}
    # FCC 3x3x3 a=4.05 / BCC 4x4x4 a=3.3 / HCP 4x4x3 a=3.2
    a = 4.05
    xyz = []
    for i, j, k in itertools.product(range(3), range(3), range(3)):
        for bx, by, bz in [(0, 0, 0), (.5, .5, 0), (.5, 0, .5), (0, .5, .5)]:
            xyz += [(i + bx) * a, (j + by) * a, (k + bz) * a]
    L = 3 * a
    c = wm._frame_cna(('lat-fcc', 0, 0, 0), mk(xyz, [[0, L]] * 3), 3.2)['counts']
    check('合成 FCC 全识别', c['FCC'] == 108, str(c))
    a = 3.3
    xyz = []
    for i, j, k in itertools.product(range(4), range(4), range(4)):
        for bx, by, bz in [(0, 0, 0), (.5, .5, .5)]:
            xyz += [(i + bx) * a, (j + by) * a, (k + bz) * a]
    L = 4 * a
    c = wm._frame_cna(('lat-bcc', 0, 0, 0), mk(xyz, [[0, L]] * 3), 3.5)['counts']
    check('合成 BCC 全识别', c['BCC'] == 128, str(c))
    a = 3.2
    cc = 1.633 * a
    xyz = []
    for i, j, k in itertools.product(range(4), range(4), range(3)):
        yb = j * a * math.sqrt(3) / 2
        xyz += [(i + (j % 2) * 0.5) * a, yb, k * cc]
        xyz += [(i + (j % 2) * 0.5 + 0.5) * a, yb + a * math.sqrt(3) / 6, (k + 0.5) * cc]
    box = [[0, 4 * a], [0, 4 * a * math.sqrt(3) / 2], [0, 3 * cc]]
    c = wm._frame_cna(('lat-hcp', 0, 0, 0), mk(xyz, box), 3.5)['counts']
    check('合成 HCP 全识别', c['HCP'] == 96, str(c))


def main():
    print('ovito %s | case=%s frame=%d' % (ovito.version_string, TRAJ, FRAME_IDX))
    our_set, ov_set, fr, elems = bench_dist_bonds()
    bench_coordination(fr, elems)
    bench_species(fr, elems)
    bench_rdf(fr, elems)
    bench_bond_hists(fr, elems)
    bench_cna(fr, elems)
    print('\n=== %d PASS %d FAIL ===' % (len(PASS), len(FAIL)))
    sys.exit(1 if FAIL else 0)


if __name__ == '__main__':
    main()
