#!/usr/bin/with-contenv bashio
#
# persist-install - Install packages that persist across container restarts
#
# Usage:
#   persist-install apk <package1> [package2] ...  - Install APK packages
#   persist-install pip <package1> [package2] ...  - Install pip packages
#   persist-install list                           - List persistent packages
#   persist-install help                           - Show this help message
#

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

PERSIST_CONFIG="/data/persistent-packages.json"

# Packages are installed as root. Claude, and a `!` command inside it, runs as
# the `claude` user: apk and pip fail there with an error that names neither
# the cause nor the way round it.
need_root() {
    if [ "$(id -u)" != "0" ]; then
        echo -e "${RED}Error:${NC} persist-install has to run as root, and this is the $(id -un) user."
        echo "Open a root shell in the terminal (a new window with Ctrl-b then c, or Bash shell"
        echo "in the session picker) and run it there."
        exit 1
    fi
}

init_config() {
    if [ ! -f "$PERSIST_CONFIG" ]; then
        echo '{"apk_packages": [], "pip_packages": []}' > "$PERSIST_CONFIG"
    fi
}

show_help() {
    echo -e "${BLUE}persist-install${NC} - Install packages that persist across container restarts"
    echo ""
    echo "Usage:"
    echo "  persist-install apk <package1> [package2] ...  - Install APK packages"
    echo "  persist-install pip <package1> [package2] ...  - Install pip packages"
    echo "  persist-install list                           - List persistent packages"
    echo "  persist-install remove apk <package>           - Remove APK package from persistence"
    echo "  persist-install remove pip <package>           - Remove pip package from persistence"
    echo "  persist-install help                           - Show this help message"
    echo ""
    echo "Examples:"
    echo "  persist-install apk vim htop"
    echo "  persist-install pip requests pandas numpy"
    echo "  persist-install list"
}

list_packages() {
    echo -e "${BLUE}Persistent Packages${NC}"
    echo "==================="
    echo ""

    echo -e "${GREEN}APK Packages:${NC}"
    local apk_packages
    apk_packages=$(jq -r '.apk_packages[]' "$PERSIST_CONFIG" 2>/dev/null || echo "")
    if [ -z "$apk_packages" ]; then
        echo "  (none)"
    else
        echo "$apk_packages" | while read -r pkg; do
            echo "  - $pkg"
        done
    fi

    echo ""
    echo -e "${GREEN}Pip Packages:${NC}"
    local pip_packages
    pip_packages=$(jq -r '.pip_packages[]' "$PERSIST_CONFIG" 2>/dev/null || echo "")
    if [ -z "$pip_packages" ]; then
        echo "  (none)"
    else
        echo "$pip_packages" | while read -r pkg; do
            echo "  - $pkg"
        done
    fi
}

install_apk() {
    init_config

    if [ $# -eq 0 ]; then
        echo -e "${RED}Error:${NC} No packages specified"
        exit 1
    fi

    local packages=("$@")

    echo -e "${BLUE}Installing APK packages:${NC} ${packages[*]}"

    if apk add --no-cache "${packages[@]}"; then
        echo -e "${GREEN}Installation successful!${NC}"

        for pkg in "${packages[@]}"; do
            if ! jq -e ".apk_packages | index(\"$pkg\")" "$PERSIST_CONFIG" > /dev/null 2>&1; then
                jq ".apk_packages += [\"$pkg\"]" "$PERSIST_CONFIG" > "${PERSIST_CONFIG}.tmp"
                mv "${PERSIST_CONFIG}.tmp" "$PERSIST_CONFIG"
                echo -e "${GREEN}+${NC} Added '$pkg' to persistent packages"
            else
                echo -e "${YELLOW}!${NC} '$pkg' already in persistent packages"
            fi
        done
    else
        echo -e "${RED}Installation failed!${NC}"
        exit 1
    fi
}

install_pip() {
    init_config

    if [ $# -eq 0 ]; then
        echo -e "${RED}Error:${NC} No packages specified"
        exit 1
    fi

    local packages=("$@")

    echo -e "${BLUE}Installing pip packages:${NC} ${packages[*]}"

    if pip3 install --break-system-packages --no-cache-dir "${packages[@]}"; then
        echo -e "${GREEN}Installation successful!${NC}"

        for pkg in "${packages[@]}"; do
            local pkg_lower
            pkg_lower=$(echo "$pkg" | tr '[:upper:]' '[:lower:]')
            if ! jq -e ".pip_packages | map(ascii_downcase) | index(\"$pkg_lower\")" "$PERSIST_CONFIG" > /dev/null 2>&1; then
                jq ".pip_packages += [\"$pkg\"]" "$PERSIST_CONFIG" > "${PERSIST_CONFIG}.tmp"
                mv "${PERSIST_CONFIG}.tmp" "$PERSIST_CONFIG"
                echo -e "${GREEN}+${NC} Added '$pkg' to persistent packages"
            else
                echo -e "${YELLOW}!${NC} '$pkg' already in persistent packages"
            fi
        done
    else
        echo -e "${RED}Installation failed!${NC}"
        exit 1
    fi
}

remove_package() {
    init_config

    local pkg_type="${1:-}"
    local pkg_name="${2:-}"

    if [ -z "$pkg_type" ] || [ -z "$pkg_name" ]; then
        echo -e "${RED}Error:${NC} Missing arguments"
        echo "Usage: persist-install remove <apk|pip> <package>"
        exit 1
    fi

    case "$pkg_type" in
        apk)
            if ! jq -e --arg p "$pkg_name" '.apk_packages | index($p)' "$PERSIST_CONFIG" > /dev/null 2>&1; then
                echo -e "${YELLOW}!${NC} '$pkg_name' was not in the persistent APK packages"
                exit 1
            fi
            jq "del(.apk_packages[] | select(. == \"$pkg_name\"))" "$PERSIST_CONFIG" > "${PERSIST_CONFIG}.tmp"
            mv "${PERSIST_CONFIG}.tmp" "$PERSIST_CONFIG"
            echo -e "${GREEN}-${NC} Removed '$pkg_name' from persistent APK packages"
            ;;
        pip)
            # The list is added to without regard to case, so it is matched so.
            pkg_name=$(echo "$pkg_name" | tr '[:upper:]' '[:lower:]')
            if ! jq -e --arg p "$pkg_name" '.pip_packages | map(ascii_downcase) | index($p)' "$PERSIST_CONFIG" > /dev/null 2>&1; then
                echo -e "${YELLOW}!${NC} '$pkg_name' was not in the persistent pip packages"
                exit 1
            fi
            jq "del(.pip_packages[] | select(ascii_downcase == \"$pkg_name\"))" "$PERSIST_CONFIG" > "${PERSIST_CONFIG}.tmp"
            mv "${PERSIST_CONFIG}.tmp" "$PERSIST_CONFIG"
            echo -e "${GREEN}-${NC} Removed '$pkg_name' from persistent pip packages"
            ;;
        *)
            echo -e "${RED}Error:${NC} Unknown package type '$pkg_type'"
            exit 1
            ;;
    esac
}

main() {
    local command="${1:-help}"
    shift || true

    case "$command" in
        apk) need_root; install_apk "$@" ;;
        pip) need_root; install_pip "$@" ;;
        list) list_packages ;;
        remove) need_root; remove_package "$@" ;;
        help|--help|-h) show_help ;;
        *)
            echo -e "${RED}Error:${NC} Unknown command '$command'"
            show_help
            exit 1
            ;;
    esac
}

main "$@"
