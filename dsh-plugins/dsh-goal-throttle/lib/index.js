// dsh-goal-throttle — goal 轮节流阀(2026-09-26;2026-10-02 修订)。
// 原理: goal-round-driver 对 armed+active 的 goal 在代理空闲时立即注入下一轮(事件驱动, 无计时器),
// 轮询永远采不到空闲窗口 —— 故见 roundsStarted 增量即暂停, 当前轮照常跑完, 只拦下一次注入。
// 到设定间隔后 resume 重新武装, 下一轮自然到来。等效"每隔 interval 注入一次", 全程公开 API。
// 间隔优先级: intervalFile(纯文本毫秒, 运行时可改免重启) > config.intervalMs ; 0=不节流。
// 纪律: 所有 goals 调用 try/catch, 任何失败只记日志绝不影响主流程; dispose 清全部定时器。
// 2026-10-02 修订(对抗审计): ①去 idle 条件(事件驱动下采不到空闲) ②pausedByUs 旁路——
// 清理分支不再把"被自己暂停的 goal"当已结束清掉唤醒定时器 ③activation 字段名纠正为 phase
// ④tryResume 双形态(ref 先试, 裸调兜底——裸调在部分时刻解析不到 current goal 炸 reading.id)
// ⑤tick 兜底复活: 定时器丢失但 goal 仍 paused-by-us 时重新尝试 resume ⑥按 goal.id 键控,
// 同 agent 换新 goal 不误用旧状态 ⑦lastRounds/pausedAt 随 agent 消失清理(长运行泄漏)。
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const name = "dsh-goal-throttle";
export const inject = ["agents", "goals"];

const DEFAULTS = {
    intervalMs: 3600000,
    intervalFile: "~/.dsh-goal-interval",
    pollMs: 15000,
    debug: false,
};

function resolveFile(p) {
    return p.startsWith("~/") ? path.join(os.homedir(), p.slice(2)) : p;
}

export function apply(ctx, config) {
    const cfg = { ...DEFAULTS, ...(config ?? {}) };
    const intervalFile = resolveFile(cfg.intervalFile || "~/x");

    function currentInterval() {
        try {
            const v = Number(fs.readFileSync(intervalFile, "utf8").toString().trim());
            if (Number.isFinite(v) && v >= 0) return v;
        } catch { /* 文件不存在/非法 -> 配置值 */ }
        const v = Number(cfg.intervalMs) || 0;
        return Number.isFinite(v) && v >= 0 ? v : 0;
    }

    const lastRounds = new Map();   // agent.id -> roundsStarted 快照
    const pausedAt = new Map();      // agent.id -> 暂停时刻(间隔文件变化后重算剩余等待)
    const pausedGoalId = new Map();  // agent.id -> 暂停时的 goal.id(换新 goal 即失效)
    const resumeFails = new Map();   // agent.id -> 连续 resume 失败次数(10 次封顶放弃)
    let lastInterval = -1;           // 上次见到的间隔值(变化即重排所有挂起计时器)
    const resumeTimers = new Map();  // agent.id -> setTimeout handle
    const pausedByUs = new Set();    // 只 resume 自己暂停的
    const MAX_RESUME_FAILS = 10;

    function ref(view) {
        return { id: view.id, revision: view.revision };
    }

    function tryPause(agent, view) {
        try { ctx.goals.pause(agent, ref(view)); return true; }
        catch (e1) {
            try { ctx.goals.pause(agent); return true; }
            catch (e2) {
                console.log("[dsh-goal-throttle] pause failed:", e1?.message ?? e1, "|", e2?.message ?? e2);
                return false;
            }
        }
    }

    function tryResume(agent, view) {
        try { ctx.goals.resume(agent, ref(view)); return true; }
        catch (e1) {
            try { ctx.goals.resume(agent); return true; }
            catch (e2) {
                console.log("[dsh-goal-throttle] resume failed:", e1?.message ?? e1, "|", e2?.message ?? e2);
                return false;
            }
        }
    }

    function clearTimer(agentId) {
        const t = resumeTimers.get(agentId);
        if (t) { clearTimeout(t); resumeTimers.delete(agentId); }
    }

    function forget(agentId) {
        clearTimer(agentId);
        pausedByUs.delete(agentId);
        pausedAt.delete(agentId);
        pausedGoalId.delete(agentId);
        resumeFails.delete(agentId);
    }

    // 到点唤醒; 失败不删 pausedByUs —— 下一轮 tick 的孤儿分支 15 秒后重试, 连败 10 次放弃
    function attemptResume(agent, agentId) {
        let view = null;
        try { view = ctx.goals.get(agent); } catch { /* agent 已消失 */ }
        if (!view || view.phase !== "paused") { forget(agentId); return true; } // goal 没了/已被外部 resume
        if (tryResume(agent, view)) {
            forget(agentId);
            return true;
        }
        const n = (resumeFails.get(agentId) ?? 0) + 1;
        resumeFails.set(agentId, n);
        if (n >= MAX_RESUME_FAILS) {
            console.log(`[dsh-goal-throttle] ⚠ resume 连败 ${n} 次, 放弃 —— goal 仍 paused, 需人工 resume (agent ${agentId})`);
            forget(agentId);
        }
        return false;
    }

    function armResume(agent, agentId, waitMs, interval) {
        clearTimer(agentId);
        const t = setTimeout(() => {
            resumeTimers.delete(agentId);
            if (!pausedByUs.has(agentId)) return;
            if (attemptResume(agent, agentId) && cfg.debug) {
                console.log(`[dsh-goal-throttle] resumed agent ${agentId} after ${interval}ms`);
            }
        }, waitMs);
        if (typeof t.unref === "function") t.unref();
        resumeTimers.set(agentId, t);
    }

    function tick() {
        let agents = [];
        try { agents = ctx.agents.list(); } catch (e) { return; }
        const seen = new Set();
        for (const agent of agents) {
            seen.add(agent.id);
            let view = null;
            try { view = ctx.goals.get(agent); } catch { continue; }
            if (!view) { forget(agent.id); lastRounds.delete(agent.id); continue; }

            const mine = pausedByUs.has(agent.id);
            // 旁路: 被自己暂停、goal 还是那一个、phase=paused —— 等定时器, 不走清理
            if (mine && pausedGoalId.get(agent.id) === view.id && view.phase === "paused") {
                if (!resumeTimers.has(agent.id)) {
                    // 定时器丢了(异常路径)但 goal 仍被我们按着 —— 兜底复活(带失败计数)
                    console.log(`[dsh-goal-throttle] orphan pause detected, reviving agent ${agent.id}`);
                    attemptResume(agent, agent.id);
                }
                continue;
            }
            // 换了新 goal / 已被外部 resume —— 旧暂停状态作废
            if (mine) forget(agent.id);

            // goal 已结束/已被别人动 -> 清理
            if (view.phase !== "active") {
                forget(agent.id);
                lastRounds.delete(agent.id);
                continue;
            }

            const rs = Number(view.roundsStarted ?? 0);
            const prev = lastRounds.get(agent.id);

            if (prev !== undefined && rs > prev) {
                // 一轮刚完成: 节流(当前轮照常跑完, 只拦下一次注入)
                const interval = currentInterval();
                if (interval > 0 && tryPause(agent, view)) {
                    pausedByUs.add(agent.id);
                    pausedAt.set(agent.id, Date.now());
                    pausedGoalId.set(agent.id, view.id);
                    armResume(agent, agent.id, interval, interval);
                    console.log(`[dsh-goal-throttle] round ${rs} done -> paused, resume in ${interval}ms (agent ${agent.id})`);
                }
            }
            lastRounds.set(agent.id, rs);
        }
        // 会话消失的 agent 清理(含 lastRounds/pausedAt/resumeFails, 防长运行泄漏)
        for (const id of [...resumeTimers.keys()]) if (!seen.has(id)) forget(id);
        for (const id of [...pausedByUs]) if (!seen.has(id)) forget(id);
        for (const id of [...resumeFails.keys()]) if (!seen.has(id)) resumeFails.delete(id);
        for (const id of [...lastRounds.keys()]) if (!seen.has(id)) lastRounds.delete(id);
        for (const id of [...pausedAt.keys()]) if (!seen.has(id)) pausedAt.delete(id);
        // 间隔文件变化即时生效: 重排挂起的 resume 计时器(改小立刻醒, 改大顺延)
        const curInt = currentInterval();
        if (lastInterval !== -1 && curInt !== lastInterval) {
            for (const [id] of [...resumeTimers.entries()]) {
                const agent = agents.find(a => a.id === id);
                if (!agent) continue;
                const waitMs = Math.max(0, curInt - (Date.now() - (pausedAt.get(id) ?? Date.now())));
                armResume(agent, id, waitMs, curInt);
                console.log(`[dsh-goal-throttle] interval ${lastInterval} -> ${curInt}, agent ${id} resume rescheduled +${waitMs}ms`);
            }
        }
        lastInterval = curInt;
    }

    const timer = setInterval(tick, Math.max(1000, Number(cfg.pollMs) || 15000));
    if (typeof timer.unref === "function") timer.unref();
    ctx.on("dispose", () => {
        clearInterval(timer);
        for (const t of resumeTimers.values()) clearTimeout(t);
        resumeTimers.clear();
    });
    console.log(`[dsh-goal-throttle] armed (interval=${currentInterval()}ms, file=${intervalFile}, poll=${cfg.pollMs}ms)`);
}
