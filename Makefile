include $(TOPDIR)/rules.mk

PKG_NAME:=luci-app-zwrt-fix
PKG_VERSION:=1.0.0
PKG_RELEASE:=1
PKG_LICENSE:=MIT
PKG_MAINTAINER:=AA9skillz-BN

LUCI_TITLE:=ZWRT Patch & Self-Heal Center
LUCI_DESCRIPTION:=Declarative atomic hotfix manager with power-loss recovery, 90s LuCI health watchdog, tamper-guarded undo, and offline self-heal toolbox for OpenWrt/ImmortalWrt.
LUCI_DEPENDS:=+luci-base +rpcd-mod-ucode +jq +flock +curl +ca-bundle
LUCI_PKGARCH:=all

include $(INCLUDE_DIR)/package.mk

define Package/luci-app-zwrt-fix
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=3. Applications
  TITLE:=$(LUCI_TITLE)
  DEPENDS:=$(LUCI_DEPENDS)
  PKGARCH:=all
endef

define Package/luci-app-zwrt-fix/description
  $(LUCI_DESCRIPTION)
endef

define Package/luci-app-zwrt-fix/conffiles
/etc/config/zwrt_fix
endef

define Build/Compile
endef

define Package/luci-app-zwrt-fix/install
	$(INSTALL_DIR) $(1)/www/luci-static/resources/view/zwrt-fix
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/zwrt-fix/overview.js $(1)/www/luci-static/resources/view/zwrt-fix/overview.js
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/zwrt-fix/overview.css $(1)/www/luci-static/resources/view/zwrt-fix/overview.css

	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) ./root/usr/sbin/zwrt-fix $(1)/usr/sbin/zwrt-fix

	$(INSTALL_DIR) $(1)/etc/init.d
	$(INSTALL_BIN) ./root/etc/init.d/zwrt-fix $(1)/etc/init.d/zwrt-fix

	$(INSTALL_DIR) $(1)/etc/uci-defaults
	$(INSTALL_BIN) ./root/etc/uci-defaults/99-zwrt-fix $(1)/etc/uci-defaults/99-zwrt-fix

	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) ./root/usr/share/luci/menu.d/luci-app-zwrt-fix.json $(1)/usr/share/luci/menu.d/luci-app-zwrt-fix.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) ./root/usr/share/rpcd/acl.d/luci-app-zwrt-fix.json $(1)/usr/share/rpcd/acl.d/luci-app-zwrt-fix.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/ucode
	$(INSTALL_DATA) ./root/usr/share/rpcd/ucode/zwrt-fix.uc $(1)/usr/share/rpcd/ucode/zwrt-fix.uc

	$(INSTALL_DIR) $(1)/etc/config
	$(INSTALL_CONF) ./root/etc/config/zwrt_fix $(1)/etc/config/zwrt_fix

	$(INSTALL_DIR) $(1)/lib/upgrade/keep.d
	$(INSTALL_DATA) ./root/lib/upgrade/keep.d/luci-app-zwrt-fix $(1)/lib/upgrade/keep.d/luci-app-zwrt-fix
endef

define Package/luci-app-zwrt-fix/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
if [ -x /etc/uci-defaults/99-zwrt-fix ]; then
	/etc/uci-defaults/99-zwrt-fix >/dev/null 2>&1 || true
fi
rm -f /tmp/luci-indexcache* 2>/dev/null || true
rm -rf /tmp/luci-modulecache/* 2>/dev/null || true
[ -x /etc/init.d/rpcd ] && /etc/init.d/rpcd reload >/dev/null 2>&1 || true
exit 0
endef

$(eval $(call BuildPackage,luci-app-zwrt-fix))
