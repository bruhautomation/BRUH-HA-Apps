#!/bin/bash

# Claude Authentication Helper
# For when the sign-in code will not paste into the terminal. The way round it
# is the panel, whose sign-in has an ordinary box for the code. Piping a code
# into `claude` does not sign in: the CLI reads piped text as a prompt.

show_auth_menu() {
    clear
    echo "╔══════════════════════════════════════════════════════════════╗"
    echo "║               Claude Authentication Helper                 ║"
    echo "╚══════════════════════════════════════════════════════════════╝"
    echo ""
    echo "Having trouble pasting the authentication code?"
    echo ""
    echo "Sign in from brAIn's panel instead. It has an ordinary box for the code,"
    echo "and the terminal uses the same sign-in:"
    echo "  - Signed out: the Insights tab, Sign in to your Claude account"
    echo "  - Signed in already: Settings (the gear) > Account > Sign in again"
    echo ""
    echo "Or try again here. To paste in the web terminal:"
    echo "  - Try Ctrl+Shift+V, or right-click"
    echo "  - Try the browser's Edit menu > Paste"
    echo "  - On mobile, long-press may show a paste option"
    echo ""
    echo "Options:"
    echo "  1) Sign in here"
    echo "  2) Exit"
    echo ""
}

main() {
    while true; do
        show_auth_menu

        echo -n "Enter your choice [1-2]: "
        read -r choice || exit 0

        case "$choice" in
            1)
                echo ""
                exec claude-run auth login
                ;;
            2)
                echo "Exiting..."
                exit 0
                ;;
            *)
                echo "Invalid choice"
                sleep 1
                ;;
        esac
    done
}

main "$@"
