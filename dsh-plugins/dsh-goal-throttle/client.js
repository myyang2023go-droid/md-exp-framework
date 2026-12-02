// dsh-goal-throttle 客户端半件(web): 在对话输入区 dock 注入一行紧凑的间隔选择器。
// 数据路径: fetch 看板 8080 /api/goal_interval(该路由对本机 3091 源放行 CORS)。
// 组件刻意极简: 纯 react.createElement, 无 CSS module, 失败静默降级(渲染空)。
window.__ModuleLoader__.load({
	id: "dsh-goal-throttle",
	factory: (require) => {
		var module = { exports: {} };
		var exports = module.exports;
		const react = require("react");

		const PRESETS = [
			{ v: 0, label: "不限流" },
			{ v: 15, label: "15分" },
			{ v: 30, label: "30分" },
			{ v: 60, label: "1时" },
			{ v: 120, label: "2时" },
			{ v: 240, label: "4时" },
		];

		function fmt(ms) {
			if (ms === 0) return "不限流";
			const m = ms / 60000;
			if (m >= 60 && m % 60 === 0) return (m / 60) + "时";
			if (m >= 1) return (Math.round(m * 10) / 10) + "分";
			return Math.round(ms / 1000) + "秒";
		}

		function ThrottleDock(_props) {
			const [ms, setMs] = react.useState(null);
			const [pending, setPending] = react.useState(null);
			const [busy, setBusy] = react.useState(false);
			const [err, setErr] = react.useState(false);
			const board = react.useMemo(
				() => location.protocol + "//" + location.hostname + ":8080",
				[]
			);
			react.useEffect(() => {
				let alive = true;
				const load = async () => {
					try {
						const r = await fetch(board + "/api/goal_interval", { cache: "no-store" });
						const d = await r.json();
						if (alive) { setMs(d.ms == null ? 3600000 : d.ms); setErr(false); }
					} catch { if (alive) setErr(true); }
				};
				load();
				const t = setInterval(load, 30000);
				return () => { alive = false; clearInterval(t); };
			}, [board]);
			const curSel = ms === null ? "-3" : String(Math.round(ms / 60000));
			const onChange = (ev) => {
				const v = Number(ev.target.value);
				if (v === -1) {
					const s = window.prompt("goal 轮最小间隔(分钟, 0=不限流):", "90");
					if (s === null) { ev.target.value = curSel; return; }
					const m = parseFloat(s);
					if (!Number.isFinite(m) || m < 0) { window.alert("无效数值"); ev.target.value = curSel; return; }
					setPending(Math.round(m * 60000));
				} else if (v >= 0) setPending(v * 60000);
			};
			const post = async (nms) => {
				try {
					const r = await fetch(board + "/api/goal_interval", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify({ ms: nms }),
					});
					if (!r.ok) { setPending(null); window.alert("保存失败(HTTP " + r.status + "),已还原"); return; }
					setMs(nms);
				} catch { setPending(null); } // 网络失败只回退选择, 不整坞消失(GET 仍可能在正常工作)
			};
			if (err) return null;
			const curMin = ms === null ? null : ms / 60000;
			const isPreset = PRESETS.some((p) => p.v === curMin);
			const pendingMin = pending === null ? null : pending / 60000;
			const dirty = pending !== null && pending !== ms;
			const btnStyle = {
				flex: "none", height: "28px", padding: "0 12px", border: "none",
				borderRadius: "8px", fontSize: "12px", cursor: dirty ? "pointer" : "default",
				background: dirty ? "var(--dsw-alias-state-business-primary, #2563eb)" : "var(--dsh-interactive-bg-hover, rgba(0,0,0,.06))",
				color: dirty ? "#fff" : "var(--dsw-alias-label-tertiary, #999)",
				transition: "all .12s",
			};
			const barStyle = {
				boxSizing: "border-box",
				width: "calc(100% - var(--dsh-composer-side-clearance) - var(--dsh-composer-side-clearance))",
				maxWidth: "calc(var(--dsh-composer-card-max-width) - 4 * var(--dsh-composer-dock-inset))",
				margin: "0 auto",
				display: "flex", alignItems: "center", gap: "10px",
				border: "1px solid var(--dsw-alias-border-l1, #e5e7eb)",
				background: "var(--dsw-specific-tip, #f8fafc)",
				borderRadius: "12px", height: "36px", padding: "4px 5px 4px 12px",
				fontSize: "13px", lineHeight: "24px",
				color: "var(--dsw-alias-label-primary, #111)",
			};
			const selStyle = {
				border: "1px solid var(--dsw-alias-border-l2, #d1d5db)",
				background: "var(--dsh-interactive-bg-hover, rgba(0,0,0,.04))",
				color: "var(--dsw-alias-label-secondary, #444)",
				borderRadius: "8px", fontSize: "12px", height: "28px",
				padding: "0 8px", outline: "none", cursor: "pointer", flex: "none",
				transition: "all .12s",
			};
			return react.createElement(
				"div", { style: { boxSizing: "border-box", width: "100%", margin: "0 auto 4px" } },
				react.createElement(
					"div", { style: barStyle, title: "goal 轮自动注入的最小间隔: 选择后点应用生效" },
					react.createElement("span", { style: { flex: "none", color: "var(--dsw-alias-label-tertiary, #888)", fontSize: "13px" } }, "⏱"),
					react.createElement("span", { style: { flex: "none", fontWeight: 500 } }, "goal轮间隔"),
					react.createElement(
						"select", { style: selStyle, value: isPreset ? String(curMin) : "-3", onChange },
						ms === null
							? react.createElement("option", { value: "-3" }, "读取中…")
							: isPreset
								? null
								: react.createElement("option", { value: "-3" }, "当前 " + fmt(ms)),
						PRESETS.map((p) =>
							react.createElement("option", { key: p.v, value: String(p.v) }, p.label)
						),
						react.createElement("option", { value: "-1" }, "自定义…")
					),
					react.createElement(
						"span",
						{ style: { marginLeft: "auto", color: dirty ? "var(--dsw-alias-state-business-primary, #2563eb)" : "var(--dsw-alias-label-primary-dimmed, #666)", fontSize: "13px" } },
						ms === null ? "" : (dirty ? fmt(ms) + " → " + fmt(pending) : fmt(ms))
					),
					react.createElement(
						"button",
						{ style: btnStyle, disabled: !dirty || busy, onClick: async () => { if (!dirty) return; setBusy(true); await post(pending); setPending(null); setBusy(false); } },
						busy ? "…" : "应用"
					)
				)
			);
		}

		const inject = ["slots"];
		function apply(ctx) {
			ctx.slots.inject("conversation.input.dock", () =>
				ctx.slots.register(
					{
						name: "conversation.input.dock",
						id: "goal-throttle",
						order: 9,
					},
					ThrottleDock
				)
			);
		}
		exports.apply = apply;
		exports.inject = inject;
		return module.exports;
	}
});
