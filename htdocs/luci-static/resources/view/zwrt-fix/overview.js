'use strict';
'require view';
'require rpc';
'require ui';

var callStatus = rpc.declare({ object: 'luci.zwrt_fix', method: 'status', expect: {} });
var callCheck = rpc.declare({ object: 'luci.zwrt_fix', method: 'check', expect: {} });
var callPreflight = rpc.declare({ object: 'luci.zwrt_fix', method: 'preflight', params: ['id'], expect: {} });
var callApply = rpc.declare({ object: 'luci.zwrt_fix', method: 'apply', params: ['id'], expect: {} });
var callUndo = rpc.declare({ object: 'luci.zwrt_fix', method: 'undo', params: ['id', 'force'], expect: {} });
var callAudit = rpc.declare({ object: 'luci.zwrt_fix', method: 'audit', params: ['limit'], expect: {} });
var callHeal = rpc.declare({ object: 'luci.zwrt_fix', method: 'heal', params: ['action'], expect: {} });
var callServiceAudit = rpc.declare({ object: 'luci.zwrt_fix', method: 'service_audit', expect: {} });
var callServiceRestart = rpc.declare({ object: 'luci.zwrt_fix', method: 'service_restart', params: ['service'], expect: {} });
var callConfigAudit = rpc.declare({ object: 'luci.zwrt_fix', method: 'config_audit', expect: {} });
var callDiagBundle = rpc.declare({ object: 'luci.zwrt_fix', method: 'diag_bundle', expect: {} });
var callSetConfig = rpc.declare({ object: 'luci.zwrt_fix', method: 'set_config', params: ['repo', 'branch', 'use_mirror', 'auto_check'], expect: {} });

function fmtTime(ts) {
	if (!ts) return '未记录';
	var d = new Date(ts * 1000);
	var p = function(n) { return (n < 10 ? '0' : '') + n; };
	return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' +
		p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}

function sevMeta(sev) {
	if (sev === 'critical') return { label: '高危修复', cls: 'zfx-sev-crit' };
	if (sev === 'recommended') return { label: '建议应用', cls: 'zfx-sev-rec' };
	return { label: '可选优化', cls: 'zfx-sev-opt' };
}

function escHtml(s) {
	return String(s == null ? '' : s)
		.replace(/&/g, '&amp;')
		.replace(/</g, '&lt;')
		.replace(/>/g, '&gt;')
		.replace(/"/g, '&quot;')
		.replace(/'/g, '&#39;');
}

function clamp(v, lo, hi) {
	return Math.max(lo, Math.min(hi, v));
}

function clipText(str, maxUnits) {
	var s = String(str == null ? '' : str);
	var units = 0;
	var out = '';
	for (var i = 0; i < s.length; i++) {
		var w = s.charCodeAt(i) > 0x7f ? 1.85 : 1;
		if (units + w > maxUnits) return out + '…';
		units += w;
		out += s.charAt(i);
	}
	return out;
}

var SERVICE_META = {
	'uhttpd':          { tier: 'control', label: 'LuCI Web 服务' },
	'rpcd':            { tier: 'control', label: 'UBUS RPC 总线' },
	'cron':            { tier: 'control', label: '计划任务守护' },
	'dnsmasq':         { tier: 'network', label: 'DNS / DHCP 服务' },
	'firewall':        { tier: 'network', label: 'nftables 防火墙' },
	'network':         { tier: 'network', label: 'netifd 网络管理' },
	'fm350d':          { tier: 'network', label: '5G 蜂窝守护' },
	'zwrt-fancontrol': { tier: 'modules', label: '温控风扇守护' },
	'zwrt-behav':      { tier: 'modules', label: '终端管控规则' },
	'zwrt-pbr':        { tier: 'modules', label: '多上行策略路由' },
	'zwrt-ledsched':   { tier: 'modules', label: 'LED 定时调度' }
};

function computeWatchdogViewModel(status) {
	var st = (status && typeof status === 'object') ? status : {};
	var raw = (st.watchdog && typeof st.watchdog === 'object') ? st.watchdog : null;
	var state = raw ? String(raw.state || 'standby') : (st.reboot_watch_id ? 'pending_reboot' : 'standby');
	var id = raw ? String(raw.id || '') : String(st.reboot_watch_id || '');
	var step = Math.max(0, Number(raw && raw.step || 0) || 0);
	var maxSteps = Math.max(1, Number(raw && raw.max_steps || 6) || 6);
	var okStreak = Math.max(0, Number(raw && raw.ok_streak || 0) || 0);
	var okTarget = Math.max(1, Number(raw && raw.ok_target || 2) || 2);
	var failStreak = Math.max(0, Number(raw && raw.fail_streak || 0) || 0);
	var failLimit = Math.max(1, Number(raw && raw.fail_limit || 3) || 3);
	var windowSec = Math.max(1, Number(raw && raw.window_sec || 90) || 90);
	var elapsedSec = Math.max(0, Number(raw && raw.elapsed_sec || 0) || 0);
	var msg = raw && raw.message ? String(raw.message) : (
		state === 'pending_reboot'
			? '待重启路由器后自动启动 90 秒看门狗健康验证'
			: '90 秒看门狗就绪：补丁应用后需连续 2/2 探测通过，连续 3 次失败自动回滚'
	);

	var progressPct = 0;
	if (state === 'verified' || state === 'rolled_back' || state === 'timeout') {
		progressPct = 100;
	} else if (state === 'probing') {
		var stepPct = Math.round((step / maxSteps) * 100);
		var timePct = elapsedSec > 0 ? Math.round((elapsedSec / windowSec) * 100) : 0;
		progressPct = clamp(Math.max(stepPct, timePct), 8, 99);
	}
	var remainingSec = state === 'probing' ? Math.max(0, windowSec - elapsedSec) : 0;

	var probe1 = 'idle';
	var probe2 = 'idle';
	if (state === 'verified') {
		probe1 = 'done';
		probe2 = 'done';
	} else if (state === 'rolled_back') {
		probe1 = 'fail';
		probe2 = 'fail';
	} else if (state === 'probing') {
		if (okStreak >= 2) {
			probe1 = 'done'; probe2 = 'done';
		} else if (okStreak === 1) {
			probe1 = 'done'; probe2 = 'active';
		} else if (failStreak > 0) {
			probe1 = 'fail'; probe2 = 'idle';
		} else {
			probe1 = 'active'; probe2 = 'idle';
		}
	}

	return {
		state: state,
		id: id,
		step: step,
		maxSteps: maxSteps,
		okStreak: okStreak,
		okTarget: okTarget,
		failStreak: failStreak,
		failLimit: failLimit,
		windowSec: windowSec,
		elapsedSec: elapsedSec,
		remainingSec: remainingSec,
		progressPct: progressPct,
		probe1: probe1,
		probe2: probe2,
		message: msg
	};
}

function renderWatchdogRingSvg(vm) {
	var m = vm || computeWatchdogViewModel({});
	var r = 44;
	var C = 2 * Math.PI * r;
	var dashOffset = C * (1 - clamp(m.progressPct, 0, 100) / 100);
	var mainTxt = '90s';
	var subTxt = '就绪待命';
	var isDashedTrack = (m.state === 'standby' || m.state === 'pending_reboot');

	if (m.state === 'pending_reboot') {
		mainTxt = '待重启'; subTxt = '开机验证';
	} else if (m.state === 'probing') {
		mainTxt = m.remainingSec + 's'; subTxt = '探测 ' + m.okStreak + '/' + m.okTarget;
	} else if (m.state === 'verified') {
		mainTxt = '✓'; subTxt = m.okTarget + '/' + m.okTarget + ' 通过';
	} else if (m.state === 'rolled_back') {
		mainTxt = '↺'; subTxt = '已回滚';
	} else if (m.state === 'timeout') {
		mainTxt = '!'; subTxt = '探测超时';
	}

	var halo = m.state === 'probing'
		? '<circle cx="56" cy="56" r="50" class="zfx-wd-halo"/>'
		: (m.state === 'rolled_back'
			? '<circle cx="56" cy="56" r="36" class="zfx-wd-inner-warn"/>'
			: '');

	var arc = m.progressPct > 0
		? '<circle cx="56" cy="56" r="' + r + '" class="zfx-wd-arc is-' + escHtml(m.state) +
			'" stroke-dasharray="' + C.toFixed(2) + '" stroke-dashoffset="' + dashOffset.toFixed(2) +
			'" transform="rotate(-90 56 56)"/>'
		: '';

	var aria = '90秒看门狗状态：' + m.state + '，' + m.message;
	return '<svg class="zfx-wd-svg is-' + escHtml(m.state) + '" viewBox="0 0 112 112" role="img" aria-label="' + escHtml(aria) + '">' +
		halo +
		'<circle cx="56" cy="56" r="' + r + '" class="zfx-wd-track' + (isDashedTrack ? ' is-dashed' : '') + ' is-' + escHtml(m.state) + '"/>' +
		arc +
		'<text x="56" y="54" text-anchor="middle" class="zfx-wd-main is-' + escHtml(m.state) + '">' + escHtml(mainTxt) + '</text>' +
		'<text x="56" y="72" text-anchor="middle" class="zfx-wd-sub">' + escHtml(subTxt) + '</text>' +
		'</svg>';
}

function computeServiceTopology(services) {
	var list = Array.isArray(services) ? services : [];
	var defs = [
		{ id: 'control', title: 'Web 管理平面', items: [] },
		{ id: 'network', title: '网络与转发平面', items: [] },
		{ id: 'modules', title: 'ZWRT 扩展模块', items: [] }
	];
	var byTier = { control: defs[0], network: defs[1], modules: defs[2] };
	var runningCount = 0, downCount = 0, standbyCount = 0, uninstalledCount = 0;

	for (var i = 0; i < list.length; i++) {
		var s = list[i] || {};
		var name = String(s.name || '');
		var meta = SERVICE_META[name] || { tier: 'modules', label: name || '未知服务' };
		var mode = s.mode === 'oneshot' ? 'oneshot' : 'daemon';
		var state = 'uninstalled';
		if (!s.installed) {
			uninstalledCount++;
		} else if (mode === 'oneshot') {
			if (s.running) { state = 'active'; runningCount++; }
			else { state = 'standby'; standbyCount++; }
		} else {
			if (s.running) { state = 'running'; runningCount++; }
			else { state = 'down'; downCount++; }
		}
		byTier[meta.tier].items.push({
			name: name,
			label: meta.label,
			mode: mode,
			installed: !!s.installed,
			running: !!s.running,
			state: state
		});
	}

	defs.forEach(function(t) {
		var hasDown = false, hasActive = false, installedCnt = 0, okCnt = 0;
		t.items.forEach(function(it) {
			if (it.installed) installedCnt++;
			if (it.state === 'down') hasDown = true;
			if (it.state === 'running' || it.state === 'active') { hasActive = true; okCnt++; }
		});
		t.installedCount = installedCnt;
		t.okCount = okCnt;
		t.status = hasDown ? 'bad' : (hasActive ? 'ok' : 'idle');
	});

	return {
		tiers: defs,
		runningCount: runningCount,
		downCount: downCount,
		standbyCount: standbyCount,
		uninstalledCount: uninstalledCount
	};
}

function renderServiceTopologySvg(topo) {
	var t = topo || computeServiceTopology([]);
	var boxes = [
		{ x: 14,  w: 184, tier: t.tiers[0] },
		{ x: 228, w: 184, tier: t.tiers[1] },
		{ x: 442, w: 184, tier: t.tiers[2] }
	];
	var parts = '';
	parts += '<path d="M 198 42 L 228 42" class="zfx-topo-edge is-' + escHtml(t.tiers[0].status) + '"/>';
	parts += '<polygon points="222,38 228,42 222,46" class="zfx-topo-arrow is-' + escHtml(t.tiers[0].status) + '"/>';
	parts += '<path d="M 412 42 L 442 42" class="zfx-topo-edge is-' + escHtml(t.tiers[1].status) + '"/>';
	parts += '<polygon points="436,38 442,42 436,46" class="zfx-topo-arrow is-' + escHtml(t.tiers[1].status) + '"/>';

	for (var i = 0; i < boxes.length; i++) {
		var b = boxes[i];
		var tr = b.tier;
		var glyph = tr.status === 'ok' ? '✓' : (tr.status === 'bad' ? '✕' : '○');
		var statTxt = tr.installedCount > 0 ? (tr.okCount + '/' + tr.installedCount + ' 活跃') : '未安装';
		parts += '<g class="zfx-topo-node is-' + escHtml(tr.status) + '">' +
			'<rect x="' + b.x + '" y="12" width="' + b.w + '" height="60" rx="12" class="zfx-topo-box"/>' +
			'<circle cx="' + (b.x + 22) + '" cy="42" r="11" class="zfx-topo-ico"/>' +
			'<text x="' + (b.x + 22) + '" y="46" text-anchor="middle" class="zfx-topo-glyph">' + escHtml(glyph) + '</text>' +
			'<svg x="' + (b.x + 40) + '" y="18" width="' + (b.w - 48) + '" height="48" overflow="hidden">' +
				'<text x="0" y="18" class="zfx-topo-title">' + escHtml(clipText(tr.title, 13)) + '</text>' +
				'<text x="0" y="38" class="zfx-topo-stat">' + escHtml(statTxt) + '</text>' +
			'</svg>' +
			'</g>';
	}
	var aria = '服务健康 3 层拓扑：运行 ' + t.runningCount + '，异常 ' + t.downCount + '，待命 ' + t.standbyCount;
	return '<svg class="zfx-topo-svg" viewBox="0 0 640 84" role="img" aria-label="' + escHtml(aria) + '">' + parts + '</svg>';
}

return view.extend({
	escHtml: escHtml,
	computeWatchdogViewModel: computeWatchdogViewModel,
	renderWatchdogRingSvg: renderWatchdogRingSvg,
	computeServiceTopology: computeServiceTopology,
	renderServiceTopologySvg: renderServiceTopologySvg,
	load: function() {
		return Promise.all([
			callStatus().catch(function() { return { ok: false }; }),
			callServiceAudit().catch(function() { return { ok: false, services: [] }; }),
			callAudit(50).catch(function() { return { ok: false, entries: [] }; })
		]);
	},

	render: function(data) {
		var self = this;
		this.st = data[0] || {};
		this.svcData = data[1] || { services: [] };
		this.auditData = data[2] || { entries: [] };
		this.activeTab = 'patches';
		this._watchTimer = null;

		var root = E('div', { 'class': 'zfx-wrap' }, [
			E('link', { 'rel': 'stylesheet', 'href': L.resource('view/zwrt-fix/overview.css') + '?v=1.2.0' }),
			this.renderHeader(),
			this.renderTabs(),
			E('div', { 'id': 'zfx-body', 'class': 'zfx-body' })
		]);

		setTimeout(function() {
			self.renderTabContent();
			if (self.st && self.st.watchdog && self.st.watchdog.state === 'probing')
				self.startWatchPoll();
		}, 0);
		return root;
	},

	stopWatchPoll: function() {
		if (this._watchTimer) {
			clearInterval(this._watchTimer);
			this._watchTimer = null;
		}
	},

	startWatchPoll: function() {
		var self = this;
		if (this._watchTimer) return;
		this._watchTimer = setInterval(function() {
			callStatus().then(function(st) {
				if (!st || !st.ok) return;
				var prevState = self.st && self.st.watchdog && self.st.watchdog.state;
				self.st = st;
				var ac = document.getElementById('zfx-applied-cnt');
				var pc = document.getElementById('zfx-pending-cnt');
				if (ac) ac.textContent = String(st.applied_count || 0);
				if (pc) pc.textContent = String(st.pending_count || 0);
				var curState = st.watchdog && st.watchdog.state;
				if (curState === 'probing') {
					var wdHost = document.getElementById('zfx-wd-host');
					if (wdHost) {
						wdHost.innerHTML = '';
						wdHost.appendChild(self.renderWatchdogCard());
					}
					return;
				}
				self.stopWatchPoll();
				if (prevState === 'probing' && st.watchdog && st.watchdog.message) {
					ui.addNotification(null, E('p', st.watchdog.message), curState === 'verified' ? 'info' : 'danger');
				}
				self.refreshAll();
			}).catch(function() {});
		}, 3000);
	},

	renderHeader: function() {
		var self = this;
		var st = this.st;
		var pills = [
			E('span', { 'class': 'zfx-pill' }, ['机型 ', E('strong', {}, st.model || st.board || '未知')]),
			E('span', { 'class': 'zfx-pill' }, ['固件日期 ', E('strong', {}, st.build_date || '未解析')]),
			E('span', { 'class': 'zfx-pill' }, ['已应用 ', E('strong', { 'id': 'zfx-applied-cnt' }, String(st.applied_count || 0))]),
			E('span', { 'class': 'zfx-pill' + ((st.critical_count || 0) > 0 ? ' zfx-pill-crit' : '') }, [
				'待修补丁 ', E('strong', { 'id': 'zfx-pending-cnt' }, String(st.pending_count || 0))
			])
		];

		return E('div', { 'class': 'zfx-hero' }, [
			E('div', { 'class': 'zfx-hero-main' }, [
				E('div', {}, [
					E('h2', { 'class': 'zfx-title' }, '补丁与修复'),
					E('p', { 'class': 'zfx-sub' }, '声明式原子热补丁 · 官方清单 SHA-256 校验 · 断电与 90 秒看门狗自动回滚 · 离线自愈')
				]),
				E('div', { 'class': 'zfx-hero-actions' }, [
					E('button', {
						'class': 'cbi-button cbi-button-action',
						'click': function(ev) { self.handleCheck(ev.currentTarget); }
					}, '检查最新补丁')
				])
			]),
			E('div', { 'class': 'zfx-pills' }, pills)
		]);
	},

	renderTabs: function() {
		var self = this;
		var tabs = [
			{ id: 'patches', label: '热补丁中心' },
			{ id: 'heal', label: '离线自愈工具箱' },
			{ id: 'audit', label: '事务审计日志' }
		];
		return E('div', { 'class': 'zfx-tabs' }, tabs.map(function(t) {
			return E('button', {
				'class': 'zfx-tab' + (self.activeTab === t.id ? ' active' : ''),
				'data-tab': t.id,
				'click': function() {
					self.activeTab = t.id;
					var btns = document.querySelectorAll('.zfx-tab');
					for (var i = 0; i < btns.length; i++)
						btns[i].classList.toggle('active', btns[i].getAttribute('data-tab') === t.id);
					self.renderTabContent();
				}
			}, t.label);
		}));
	},

	refreshAll: function() {
		var self = this;
		return Promise.all([
			callStatus().catch(function() { return self.st; }),
			callServiceAudit().catch(function() { return self.svcData; }),
			callAudit(50).catch(function() { return self.auditData; })
		]).then(function(res) {
			self.st = res[0] || self.st;
			self.svcData = res[1] || self.svcData;
			self.auditData = res[2] || self.auditData;
			var ac = document.getElementById('zfx-applied-cnt');
			var pc = document.getElementById('zfx-pending-cnt');
			if (ac) ac.textContent = String(self.st.applied_count || 0);
			if (pc) {
				pc.textContent = String(self.st.pending_count || 0);
				if (pc.parentNode && pc.parentNode.classList)
					pc.parentNode.classList.toggle('zfx-pill-crit', (self.st.critical_count || 0) > 0);
			}
			self.renderTabContent();
		});
	},

	handleCheck: function(btn) {
		var self = this;
		if (btn) btn.disabled = true;
		ui.addNotification(null, E('p', '正在直连官方 GitHub 拉取权威补丁清单…'), 'info');
		callCheck().then(function(res) {
			if (btn) btn.disabled = false;
			if (!res || !res.ok) {
				ui.addNotification(null, E('p', (res && res.error) || '检查补丁失败'), 'danger');
				return;
			}
			ui.addNotification(null, E('p', '清单已更新：适用待修补丁 ' + (res.pending_count || 0) + ' 个'), 'info');
			return self.refreshAll();
		}).catch(function(e) {
			if (btn) btn.disabled = false;
			ui.addNotification(null, E('p', '请求失败：' + e.message), 'danger');
		});
	},

	renderTabContent: function() {
		var host = document.getElementById('zfx-body');
		if (!host) return;
		host.innerHTML = '';
		if (this.activeTab === 'patches') host.appendChild(this.renderPatchesTab());
		else if (this.activeTab === 'heal') host.appendChild(this.renderHealTab());
		else host.appendChild(this.renderAuditTab());
	},

	renderWatchdogCard: function() {
		var vm = computeWatchdogViewModel(this.st);
		var ringHost = E('div', { 'class': 'zfx-wd-ring-host' });
		ringHost.innerHTML = renderWatchdogRingSvg(vm);

		function probePill(label, pState) {
			var ico = pState === 'done' ? '✓ ' : (pState === 'active' ? '● ' : (pState === 'fail' ? '✕ ' : '○ '));
			return E('span', { 'class': 'zfx-wd-step is-' + pState }, ico + label);
		}

		return E('section', { 'class': 'zfx-card zfx-wd-card is-' + vm.state }, [
			E('div', { 'class': 'zfx-wd-layout' }, [
				ringHost,
				E('div', { 'class': 'zfx-wd-info' }, [
					E('div', { 'class': 'zfx-wd-top' }, [
						E('strong', {}, '90 秒 LuCI 健康看门狗'),
						vm.id ? E('code', { 'class': 'zfx-wd-id' }, vm.id) : E('span', { 'class': 'zfx-badge zfx-sev-opt' }, '自动保护已就绪')
					]),
					E('div', { 'class': 'zfx-wd-stepper' }, [
						probePill('探测 1/2 (uhttpd + ubus)', vm.probe1),
						E('span', { 'class': 'zfx-wd-sep' }, '→'),
						probePill('探测 2/2 (锁定验证)', vm.probe2),
						E('span', { 'class': 'zfx-wd-fail' + (vm.failStreak > 0 ? ' is-warn' : '') },
							'失败容忍 ' + vm.failStreak + '/' + vm.failLimit)
					]),
					E('div', { 'class': 'zfx-wd-msg' }, vm.message),
					E('div', { 'class': 'zfx-wd-trust' },
						'安全信任边界：补丁清单与 SHA-256 始终直连官方 GitHub 拉取；写入前逐一验签并执行语法预检。')
				])
			])
		]);
	},

	renderPatchesTab: function() {
		var self = this;
		var st = this.st;
		var patches = Array.isArray(st.patches) ? st.patches : [];

		var banner = E('div', { 'id': 'zfx-wd-host' }, [ this.renderWatchdogCard() ]);

		var listNode;
		if (!patches.length) {
			listNode = E('div', { 'class': 'zfx-empty' }, [
				E('div', { 'class': 'zfx-empty-title' }, '当前暂无待应用热补丁'),
				E('div', { 'class': 'zfx-empty-sub' }, '上次检查时间：' + fmtTime(st.checked_at) + '。点击右上角「检查最新补丁」向官方仓库同步最新清单。')
			]);
		} else {
			listNode = E('div', { 'class': 'zfx-grid' }, patches.map(function(p) {
				var sm = sevMeta(p.severity);
				var badges = [
					E('span', { 'class': 'zfx-badge ' + sm.cls }, sm.label),
					p.applied ? E('span', { 'class': 'zfx-badge zfx-sev-done' }, p.verified ? '已应用 · 已验证' : '已应用') : '',
					p.reboot_required ? E('span', { 'class': 'zfx-badge zfx-sev-warn' }, '需重启生效') : '',
					!p.eligible ? E('span', { 'class': 'zfx-badge zfx-sev-muted' }, '不适用') : ''
				];

				var actions = [];
				if (p.applied) {
					actions.push(E('button', {
						'class': 'cbi-button cbi-button-remove',
						'click': function() { self.confirmUndo(p); }
					}, '撤销回滚'));
				} else if (p.eligible) {
					actions.push(E('button', {
						'class': 'cbi-button',
						'click': function() { self.showPreflight(p); }
					}, '变更预览'));
					actions.push(E('button', {
						'class': 'cbi-button cbi-button-positive',
						'click': function() { self.confirmApply(p); }
					}, '立即应用'));
				}

				return E('div', { 'class': 'zfx-card' + (!p.eligible ? ' is-dim' : '') }, [
					E('div', { 'class': 'zfx-card-top' }, [
						E('div', { 'class': 'zfx-card-id' }, p.id),
						E('div', { 'class': 'zfx-badges' }, badges)
					]),
					E('div', { 'class': 'zfx-card-title' }, p.title || p.id),
					E('div', { 'class': 'zfx-card-desc' }, p.summary || ''),
					!p.eligible && p.ineligible_reason
						? E('div', { 'class': 'zfx-inelig' }, '原因：' + p.ineligible_reason)
						: '',
					E('div', { 'class': 'zfx-card-meta' }, [
						E('span', {}, '文件数：' + ((p.files && p.files.length) || 0)),
						E('span', {}, '适用版本：' + (p.min_build || '不限') + ' ~ ' + (p.max_build || '不限')),
						p.applied_at ? E('span', {}, '应用时间：' + fmtTime(p.applied_at)) : ''
					]),
					E('div', { 'class': 'zfx-card-actions' }, actions)
				]);
			}));
		}

		// Source configuration card
		var repoInp = E('input', { 'type': 'text', 'class': 'cbi-input-text', 'value': st.repo || 'AA9skillz-BN/OpenWRT-CI' });
		var brInp = E('input', { 'type': 'text', 'class': 'cbi-input-text', 'value': st.branch || 'main' });
		var mirChk = E('input', { 'type': 'checkbox', 'checked': st.use_mirror !== false ? 'checked' : null });
		var autoChk = E('input', { 'type': 'checkbox', 'checked': st.auto_check !== false ? 'checked' : null });

		var cfgBox = E('div', { 'class': 'zfx-card zfx-cfg' }, [
			E('div', { 'class': 'zfx-card-title' }, '补丁源与自动巡检设置'),
			E('div', { 'class': 'zfx-form-grid' }, [
				E('label', {}, ['GitHub 仓库（owner/repo）', repoInp]),
				E('label', {}, ['分支名称', brInp]),
				E('label', { 'class': 'zfx-chk' }, [mirChk, ' 载荷下载启用国内镜像加速（清单仍直连官方 GitHub）']),
				E('label', { 'class': 'zfx-chk' }, [autoChk, ' 启用每日 04:45 轻量补丁检查（为仪表盘提供待修提示）'])
			]),
			E('div', { 'class': 'zfx-card-actions' }, [
				E('button', {
					'class': 'cbi-button cbi-button-apply',
					'click': function() {
						callSetConfig(repoInp.value.trim(), brInp.value.trim(), !!mirChk.checked, !!autoChk.checked)
							.then(function(r) {
								if (!r || !r.ok) {
									ui.addNotification(null, E('p', (r && r.error) || '保存失败'), 'danger');
									return;
								}
								ui.addNotification(null, E('p', '补丁源设置已保存'), 'info');
								return self.refreshAll();
							});
					}
				}, '保存源配置')
			])
		]);

		return E('div', { 'class': 'zfx-stack' }, [banner, listNode, cfgBox]);
	},

	showPreflight: function(p) {
		var self = this;
		callPreflight(p.id).then(function(res) {
			if (!res || !res.ok) {
				ui.addNotification(null, E('p', (res && res.error) || '预检失败'), 'danger');
				return;
			}
			var rows = (res.files || []).map(function(f) {
				return E('tr', {}, [
					E('td', {}, E('code', {}, f.dst)),
					E('td', {}, f.action === 'replace' ? '替换原文件' : '新增文件'),
					E('td', {}, f.mode),
					E('td', {}, E('code', { 'class': 'zfx-sha' }, (f.target_sha256 || '').slice(0, 12) + '…'))
				]);
			});
			ui.showModal('补丁变更预检：' + p.id, [
				E('p', {}, p.summary || ''),
				E('table', { 'class': 'table zfx-table' }, [
					E('tr', { 'class': 'tr table-titles' }, [
						E('th', {}, '目标路径'), E('th', {}, '变更方式'), E('th', {}, '权限'), E('th', {}, '目标 SHA-256')
					])
				].concat(rows)),
				E('div', { 'class': 'right' }, [
					E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, '关闭'),
					' ',
					E('button', {
						'class': 'cbi-button cbi-button-positive',
						'click': function() { ui.hideModal(); self.confirmApply(p); }
					}, '确认应用此补丁')
				])
			]);
		});
	},

	confirmApply: function(p) {
		var self = this;
		ui.showModal('确认应用热补丁', [
			E('p', {}, '即将原子应用补丁 ' + p.id + '（' + (p.title || '') + '）。应用前将自动备份原文件并执行 SHA-256 与语法预检；若应用后 LuCI 失联，看门狗将在 90 秒内自动回滚。'),
			E('div', { 'class': 'right' }, [
				E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, '取消'),
				' ',
				E('button', {
					'class': 'cbi-button cbi-button-positive',
					'click': function() {
						ui.hideModal();
						callApply(p.id).then(function(r) {
							if (!r || !r.ok) {
								ui.addNotification(null, E('p', (r && r.error) || '补丁应用失败'), 'danger');
								return;
							}
							ui.addNotification(null, E('p', r.message || '补丁已应用'), 'info');
							if (r.watch_started) self.startWatchPoll();
							return self.refreshAll();
						});
					}
				}, '开始应用')
			])
		]);
	},

	confirmUndo: function(p) {
		var self = this;
		var forceChk = E('input', { 'type': 'checkbox' });
		ui.showModal('确认撤销补丁：' + p.id, [
			E('p', {}, '撤销操作将恢复补丁应用前备份的原始文件，并删除补丁新增的文件。默认开启冲突保护：若目标文件已被后续补丁或热更新修改，将自动拦截。'),
			E('label', { 'class': 'zfx-chk' }, [forceChk, ' 强制覆盖（忽略文件变更冲突保护）']),
			E('div', { 'class': 'right', 'style': 'margin-top:14px' }, [
				E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, '取消'),
				' ',
				E('button', {
					'class': 'cbi-button cbi-button-remove',
					'click': function() {
						var f = !!forceChk.checked;
						ui.hideModal();
						callUndo(p.id, f).then(function(r) {
							if (!r || !r.ok) {
								var extra = (r && r.conflicts && r.conflicts.length) ? '（冲突文件：' + r.conflicts.join(', ') + '）' : '';
								ui.addNotification(null, E('p', ((r && r.error) || '撤销失败') + extra), 'danger');
								return;
							}
							ui.addNotification(null, E('p', r.message || '补丁已撤销'), 'info');
							return self.refreshAll();
						});
					}
				}, '确认撤销')
			])
		]);
	},

	showConfigAuditModal: function(res) {
		var checks = (res && Array.isArray(res.checks)) ? res.checks : [];
		var rows = checks.map(function(c) {
			var cls = c.status === 'pass' ? 'zfx-sev-done' : (c.status === 'fail' ? 'zfx-sev-crit' : 'zfx-sev-muted');
			var txt = c.status === 'pass' ? '通过' : (c.status === 'fail' ? '异常' : '跳过');
			return E('tr', {}, [
				E('td', {}, E('strong', {}, c.label || c.id || '')),
				E('td', {}, E('span', { 'class': 'zfx-badge ' + cls }, txt)),
				E('td', {}, c.detail || '')
			]);
		});
		ui.showModal('系统配置语法体检报告', [
			E('p', {}, (res && res.all_passed) ? '全部核心配置语法校验通过，未发现解析错误。' : '检测到以下配置语法异常，请根据详情定位排查：'),
			E('table', { 'class': 'table zfx-table' }, [
				E('tr', { 'class': 'tr table-titles' }, [
					E('th', {}, '检查项'), E('th', {}, '状态'), E('th', {}, '诊断详情')
				])
			].concat(rows)),
			E('div', { 'class': 'right', 'style': 'margin-top:12px' }, [
				E('button', { 'class': 'cbi-button cbi-button-action', 'click': ui.hideModal }, '关闭')
			])
		]);
	},

	showDiagBundleModal: function(res) {
		var txt = String((res && res.content) || '');
		var fname = String((res && res.filename) || 'zwrt-diag.txt');
		var kb = ((Number(res && res.bytes || txt.length) || 0) / 1024).toFixed(1);
		var copyBtn = E('button', {
			'class': 'cbi-button',
			'click': function() {
				if (navigator.clipboard && navigator.clipboard.writeText) {
					navigator.clipboard.writeText(txt).then(function() {
						copyBtn.textContent = '已复制';
					}).catch(function() {});
				} else {
					var ta = document.createElement('textarea');
					ta.value = txt;
					document.body.appendChild(ta);
					ta.select();
					try { document.execCommand('copy'); copyBtn.textContent = '已复制'; } catch (e) {}
					document.body.removeChild(ta);
				}
			}
		}, '复制脱敏文本');
		var dlBtn = E('button', {
			'class': 'cbi-button cbi-button-positive',
			'click': function() {
				try {
					var blob = new Blob([txt], { type: 'text/plain;charset=utf-8' });
					var url = URL.createObjectURL(blob);
					var a = document.createElement('a');
					a.href = url;
					a.download = fname;
					document.body.appendChild(a);
					a.click();
					document.body.removeChild(a);
					setTimeout(function() { URL.revokeObjectURL(url); }, 1000);
				} catch (e) {
					ui.addNotification(null, E('p', '下载失败：' + e.message), 'danger');
				}
			}
		}, '下载 .txt 诊断包');

		ui.showModal('脱敏系统诊断包预览', [
			E('p', {}, '已自动脱敏密码、密钥、Token、PPPoE 账号、IMEI/ICCID、公网 IP 及 MAC 主机段，体积 ' + kb + ' KB' + (res && res.truncated ? '（已截断至 96 KB 上限）' : '') + '。'),
			E('pre', { 'class': 'zfx-diag-pre' }, txt),
			E('div', { 'class': 'right', 'style': 'margin-top:12px' }, [
				E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, '关闭'),
				' ', copyBtn, ' ', dlBtn
			])
		]);
	},

	renderHealTab: function() {
		var self = this;
		var tools = [
			{ id: 'luci_cache', title: '清理 LuCI 缓存并重载 rpcd', desc: '解决页面菜单异常、空白或缓存过期，无损重载 rpcd 并探测 uhttpd 健康。' },
			{ id: 'net_flush', title: '刷新卸载流表、连接与 DNS 缓存', desc: '先刷新 nftables 卸载流表 (inet fw4 ft) 再清空 conntrack 并重载 dnsmasq，彻底解决流表残留断流。' },
			{ id: 'ntp_sync', title: '立即执行 NTP 网络校时', desc: '立即同步系统时钟，修复断电重启后时间漂移导致的 HTTPS / 证书校验失败。' },
			{ id: 'space_clean', title: '清理软件包与临时缓存', desc: '释放 apk/opkg 缓存及孤立临时目录，腾出 Overlay 可用空间。' },
			{ id: 'service_audit', title: '刷新关键服务健康巡检', desc: '即时复查全部 11 项核心系统服务与 ZWRT 服务运行状态。' }
		];

		var cardsList = tools.map(function(t) {
			return E('div', { 'class': 'zfx-card' }, [
				E('div', { 'class': 'zfx-card-title' }, t.title),
				E('div', { 'class': 'zfx-card-desc' }, t.desc),
				E('div', { 'class': 'zfx-card-actions' }, [
					E('button', {
						'class': 'cbi-button cbi-button-action',
						'click': function(ev) {
							var b = ev.currentTarget;
							b.disabled = true;
							callHeal(t.id).then(function(r) {
								b.disabled = false;
								if (!r || !r.ok) {
									ui.addNotification(null, E('p', (r && r.error) || '执行失败'), 'danger');
									return;
								}
								ui.addNotification(null, E('p', r.message || '自愈操作已完成'), 'info');
								return self.refreshAll();
							}).catch(function(e) {
								b.disabled = false;
								ui.addNotification(null, E('p', '执行失败：' + e.message), 'danger');
							});
						}
					}, '立即执行')
				])
			]);
		});

		cardsList.push(E('div', { 'class': 'zfx-card' }, [
			E('div', { 'class': 'zfx-card-title' }, '系统配置语法体检'),
			E('div', { 'class': 'zfx-card-desc' }, '只读校验 fw4 防火墙、运行时 dnsmasq 配置、全量 UCI 文件及 crontab 格式，一键定位语法错误。'),
			E('div', { 'class': 'zfx-card-actions' }, [
				E('button', {
					'class': 'cbi-button cbi-button-action',
					'click': function(ev) {
						var b = ev.currentTarget;
						b.disabled = true;
						callConfigAudit().then(function(r) {
							b.disabled = false;
							if (!r || !r.ok) {
								ui.addNotification(null, E('p', (r && r.error) || '体检失败'), 'danger');
								return;
							}
							self.showConfigAuditModal(r);
						}).catch(function(e) {
							b.disabled = false;
							ui.addNotification(null, E('p', '体检失败：' + e.message), 'danger');
						});
					}
				}, '开始语法体检')
			])
		]));

		cardsList.push(E('div', { 'class': 'zfx-card' }, [
			E('div', { 'class': 'zfx-card-title' }, '导出脱敏系统诊断包'),
			E('div', { 'class': 'zfx-card-desc' }, '一键汇总系统、接口、服务、体检与日志并自动脱敏密码/Token/PPPoE 账号/公网 IP/MAC 主机段（上限 96 KB）。'),
			E('div', { 'class': 'zfx-card-actions' }, [
				E('button', {
					'class': 'cbi-button cbi-button-action',
					'click': function(ev) {
						var b = ev.currentTarget;
						b.disabled = true;
						callDiagBundle().then(function(r) {
							b.disabled = false;
							if (!r || !r.ok) {
								ui.addNotification(null, E('p', (r && r.error) || '生成诊断包失败'), 'danger');
								return;
							}
							self.showDiagBundleModal(r);
						}).catch(function(e) {
							b.disabled = false;
							ui.addNotification(null, E('p', '生成诊断包失败：' + e.message), 'danger');
						});
					}
				}, '生成脱敏诊断包')
			])
		]));

		var toolCards = E('div', { 'class': 'zfx-grid' }, cardsList);

		var svcs = (this.svcData && Array.isArray(this.svcData.services)) ? this.svcData.services : [];
		var topo = computeServiceTopology(svcs);
		var topoSvgHost = E('div', { 'class': 'zfx-topo-svg-wrap' });
		topoSvgHost.innerHTML = renderServiceTopologySvg(topo);

		var tierNodes = topo.tiers.map(function(tier) {
			var cards = tier.items.map(function(it) {
				var stCls = 'zfx-sev-muted';
				var stTxt = '— 未安装';
				if (it.state === 'running') { stCls = 'zfx-sev-done'; stTxt = '● 运行中'; }
				else if (it.state === 'active') { stCls = 'zfx-sev-done'; stTxt = '◆ 规则生效'; }
				else if (it.state === 'standby') { stCls = 'zfx-sev-opt'; stTxt = '○ 按需待命'; }
				else if (it.state === 'down') { stCls = 'zfx-sev-crit'; stTxt = '✕ 未运行'; }

				return E('div', { 'class': 'zfx-svc-card is-' + it.state }, [
					E('div', { 'class': 'zfx-svc-head' }, [
						E('div', { 'class': 'zfx-svc-name' }, [
							E('strong', {}, it.label),
							E('code', {}, it.name)
						]),
						E('span', { 'class': 'zfx-badge ' + stCls }, stTxt)
					]),
					E('div', { 'class': 'zfx-svc-foot' }, [
						E('span', { 'class': 'zfx-svc-mode' }, it.mode === 'oneshot' ? '一次性规则' : '常驻守护'),
						it.installed ? E('button', {
							'type': 'button',
							'class': 'cbi-button',
							'click': function(ev) {
								var b = ev.currentTarget;
								b.disabled = true;
								callServiceRestart(it.name).then(function(r) {
									b.disabled = false;
									ui.addNotification(null, E('p', (r && r.message) || ('已重启 ' + it.name)), (r && r.ok) ? 'info' : 'danger');
									return self.refreshAll();
								}).catch(function() { b.disabled = false; });
							}
						}, '重启服务') : E('span', { 'class': 'zfx-svc-mode' }, '未安装')
					])
				]);
			});
			return E('div', { 'class': 'zfx-tier-grp' }, [
				E('div', { 'class': 'zfx-tier-hdr' }, [
					E('span', { 'class': 'zfx-tier-dot is-' + tier.status }),
					E('strong', {}, tier.title),
					E('span', { 'class': 'zfx-tier-cnt' }, tier.okCount + '/' + tier.installedCount + ' 活跃')
				]),
				E('div', { 'class': 'zfx-svc-grid' }, cards)
			]);
		});

		var svcCard = E('div', { 'class': 'zfx-card zfx-topo-panel' }, [
			E('div', { 'class': 'zfx-card-top' }, [
				E('div', { 'class': 'zfx-card-title' }, '关键服务健康拓扑'),
				E('div', { 'class': 'zfx-badges' }, [
					E('span', { 'class': 'zfx-badge zfx-sev-done' }, '正常 ' + topo.runningCount),
					topo.downCount > 0 ? E('span', { 'class': 'zfx-badge zfx-sev-crit' }, '异常 ' + topo.downCount) : '',
					topo.standbyCount > 0 ? E('span', { 'class': 'zfx-badge zfx-sev-opt' }, '待命 ' + topo.standbyCount) : ''
				])
			]),
			topoSvgHost,
			E('div', { 'class': 'zfx-tiers' }, tierNodes)
		]);

		return E('div', { 'class': 'zfx-stack' }, [toolCards, svcCard]);
	},

	renderAuditTab: function() {
		var entries = (this.auditData && Array.isArray(this.auditData.entries)) ? this.auditData.entries : [];
		if (!entries.length) {
			return E('div', { 'class': 'zfx-empty' }, [
				E('div', { 'class': 'zfx-empty-title' }, '暂无事务审计记录'),
				E('div', { 'class': 'zfx-empty-sub' }, '所有补丁应用、撤销、看门狗回滚、跨固件清理与自愈操作都会持久化记录于此。')
			]);
		}
		var rows = entries.map(function(e) {
			return E('tr', {}, [
				E('td', {}, fmtTime(e.ts)),
				E('td', {}, E('code', {}, e.action || '')),
				E('td', {}, e.id || '-'),
				E('td', {}, E('span', { 'class': 'zfx-badge ' + (e.ok ? 'zfx-sev-done' : 'zfx-sev-crit') }, e.ok ? '成功' : '失败')),
				E('td', {}, (e.detail || e.reason || ''))
			]);
		});
		return E('div', { 'class': 'zfx-card' }, [
			E('table', { 'class': 'table zfx-table' }, [
				E('tr', { 'class': 'tr table-titles' }, [
					E('th', {}, '时间'), E('th', {}, '动作'), E('th', {}, '目标'), E('th', {}, '结果'), E('th', {}, '详情')
				])
			].concat(rows))
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
