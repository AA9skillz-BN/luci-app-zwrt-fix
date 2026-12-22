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

return view.extend({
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

		var root = E('div', { 'class': 'zfx-wrap' }, [
			E('link', { 'rel': 'stylesheet', 'href': L.resource('view/zwrt-fix/overview.css') + '?v=1.0.0' }),
			this.renderHeader(),
			this.renderTabs(),
			E('div', { 'id': 'zfx-body', 'class': 'zfx-body' })
		]);

		setTimeout(function() { self.renderTabContent(); }, 0);
		return root;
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

	renderPatchesTab: function() {
		var self = this;
		var st = this.st;
		var patches = Array.isArray(st.patches) ? st.patches : [];

		var banner = E('div', { 'class': 'zfx-notice' }, [
			E('strong', {}, '安全信任模型：'),
			'补丁清单（含权威 SHA-256）始终直连官方 GitHub 拉取，绝不经过第三方镜像；启用加速仅用于下载载荷文件并在写入前逐一验签与语法预检。',
			st.reboot_watch_id ? E('div', { 'class': 'zfx-warn-line' }, '待验证补丁：' + st.reboot_watch_id + '（重启路由器后将自动执行 90 秒看门狗健康验证）') : ''
		]);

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

	renderHealTab: function() {
		var self = this;
		var tools = [
			{ id: 'luci_cache', title: '清理 LuCI 缓存并重载 rpcd', desc: '解决页面菜单异常、空白或缓存过期，无损重载 rpcd 并探测 uhttpd 健康。' },
			{ id: 'net_flush', title: '刷新连接流表与 DNS 缓存', desc: '清空残留连接跟踪条目并重载 dnsmasq，快速缓解网页打不开或域名解析过期。' },
			{ id: 'ntp_sync', title: '立即执行 NTP 网络校时', desc: '立即同步系统时钟，修复断电重启后时间漂移导致的 HTTPS / 证书校验失败。' },
			{ id: 'space_clean', title: '清理软件包与临时缓存', desc: '释放 apk/opkg 缓存及孤立临时目录，腾出 Overlay 可用空间。' },
			{ id: 'service_audit', title: '刷新关键服务健康巡检', desc: '即时复查核心系统服务与 ZWRT 服务运行状态。' }
		];

		var toolCards = E('div', { 'class': 'zfx-grid' }, tools.map(function(t) {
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
		}));

		var svcs = (this.svcData && Array.isArray(this.svcData.services)) ? this.svcData.services : [];
		var svcRows = svcs.map(function(s) {
			var stateBadge = !s.installed
				? E('span', { 'class': 'zfx-badge zfx-sev-muted' }, '未安装')
				: (s.mode === 'oneshot'
					? (s.running
						? E('span', { 'class': 'zfx-badge zfx-sev-done' }, '规则生效')
						: E('span', { 'class': 'zfx-badge zfx-sev-opt' }, '按需待命'))
					: (s.running
						? E('span', { 'class': 'zfx-badge zfx-sev-done' }, '运行中')
						: E('span', { 'class': 'zfx-badge zfx-sev-crit' }, '未运行')));
			return E('tr', {}, [
				E('td', {}, E('code', {}, s.name)),
				E('td', {}, stateBadge),
				E('td', {}, s.installed ? E('button', {
					'class': 'cbi-button',
					'click': function() {
						callServiceRestart(s.name).then(function(r) {
							ui.addNotification(null, E('p', (r && r.message) || ('已重启 ' + s.name)), (r && r.ok) ? 'info' : 'danger');
							return self.refreshAll();
						});
					}
				}, '重启服务') : '-')
			]);
		});

		var svcCard = E('div', { 'class': 'zfx-card' }, [
			E('div', { 'class': 'zfx-card-title' }, '关键服务健康矩阵'),
			E('table', { 'class': 'table zfx-table' }, [
				E('tr', { 'class': 'tr table-titles' }, [
					E('th', {}, '服务名称'), E('th', {}, '运行状态'), E('th', {}, '操作')
				])
			].concat(svcRows))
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
