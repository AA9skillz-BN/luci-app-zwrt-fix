'use strict';

import { popen } from 'fs';

const CLI = '/usr/sbin/zwrt-fix';

function sh_quote(s) {
	return "'" + replace(s + '', "'", "'\\''") + "'";
}

function run_json(cmd) {
	let p = popen(cmd + ' 2>/dev/null', 'r');
	if (!p)
		return { ok: false, error: '无法启动 zwrt-fix 后端引擎' };
	let out = p.read('all') || '';
	p.close();
	try {
		let d = json(out);
		return (type(d) == 'object') ? d : { ok: false, error: '后端返回非对象数据' };
	} catch (e) {
		return { ok: false, error: '解析后端输出失败', raw: substr(out, 0, 240) };
	}
}

function valid_id(s) {
	return type(s) == 'string' && match(s, /^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$/) != null;
}

function valid_repo(s) {
	return type(s) == 'string' && match(s, /^[A-Za-z0-9._-]{1,64}\/[A-Za-z0-9._-]{1,64}$/) != null;
}

function valid_branch(s) {
	return type(s) == 'string' && match(s, /^[A-Za-z0-9._\/-]{1,64}$/) != null && index(s, '..') < 0;
}

const VALID_HEAL = {
	luci_cache: true,
	net_flush: true,
	ntp_sync: true,
	space_clean: true,
	service_audit: true,
	config_audit: true
};

const VALID_SERVICES = {
	rpcd: true,
	uhttpd: true,
	dnsmasq: true,
	firewall: true,
	network: true,
	fm350d: true,
	'zwrt-fancontrol': true,
	'zwrt-behav': true,
	'zwrt-pbr': true,
	'zwrt-ledsched': true,
	cron: true
};

const methods = {
	status: {
		call: function() {
			return run_json(CLI + ' status');
		}
	},

	check: {
		call: function() {
			return run_json(CLI + ' check --cache');
		}
	},

	preflight: {
		args: { id: 'string' },
		call: function(req) {
			let id = (req && req.args) ? req.args.id : '';
			if (!valid_id(id))
				return { ok: false, error: '补丁 ID 格式非法' };
			return run_json(CLI + ' preflight ' + sh_quote(id));
		}
	},

	apply: {
		args: { id: 'string' },
		call: function(req) {
			let id = (req && req.args) ? req.args.id : '';
			if (!valid_id(id))
				return { ok: false, error: '补丁 ID 格式非法' };
			return run_json(CLI + ' apply ' + sh_quote(id));
		}
	},

	undo: {
		args: { id: 'string', force: true },
		call: function(req) {
			let id = (req && req.args) ? req.args.id : '';
			if (!valid_id(id))
				return { ok: false, error: '补丁 ID 格式非法' };
			let cmd = CLI + ' undo ' + sh_quote(id);
			if (req && req.args && req.args.force)
				cmd += ' --force';
			return run_json(cmd);
		}
	},

	audit: {
		args: { limit: 50 },
		call: function(req) {
			let lim = (req && req.args && req.args.limit > 0) ? +req.args.limit : 50;
			if (lim > 100) lim = 100;
			return run_json(CLI + ' audit ' + lim);
		}
	},

	heal: {
		args: { action: 'string' },
		call: function(req) {
			let act = (req && req.args) ? req.args.action : '';
			if (!VALID_HEAL[act])
				return { ok: false, error: '不支持的自愈操作' };
			return run_json(CLI + ' heal ' + sh_quote(act));
		}
	},

	service_audit: {
		call: function() {
			return run_json(CLI + ' service-audit');
		}
	},

	config_audit: {
		call: function() {
			return run_json(CLI + ' config-audit');
		}
	},

	diag_bundle: {
		call: function() {
			return run_json(CLI + ' diag-bundle');
		}
	},

	service_restart: {
		args: { service: 'string' },
		call: function(req) {
			let svc = (req && req.args) ? req.args.service : '';
			if (!VALID_SERVICES[svc])
				return { ok: false, error: '不在白名单内的服务禁止重启' };
			return run_json(CLI + ' service-restart ' + sh_quote(svc));
		}
	},

	set_config: {
		args: { repo: 'string', branch: 'string', use_mirror: true, auto_check: true },
		call: function(req) {
			let a = (req && req.args) ? req.args : {};
			if (!valid_repo(a.repo))
				return { ok: false, error: '补丁源仓库格式应为 owner/repo' };
			if (!valid_branch(a.branch))
				return { ok: false, error: '分支名称格式无效' };
			let cmd = CLI + ' set-config --repo ' + sh_quote(a.repo) +
				' --branch ' + sh_quote(a.branch) +
				' --use-mirror ' + (a.use_mirror ? '1' : '0') +
				' --auto-check ' + (a.auto_check ? '1' : '0');
			return run_json(cmd);
		}
	}
};

return { 'luci.zwrt_fix': methods };
