#!/bin/bash
set -euo pipefail

APP="Maison Pakken"
echo "============================================"
echo "  $APP - Deploiement"
echo "============================================"
echo ""

if command -v docker &> /dev/null; then
    echo "Mode de deploiement:"
    echo "1. Docker (production, recommande)"
    echo "2. Direct (developpement)"
    echo "3. Setup complet (production bare-metal)"
    echo ""
    read -p "Choix [1-3]: " choice

    case $choice in
        1)
            echo "Deploiement Docker..."
            docker compose up -d --build
            echo ""
            echo "Application disponible sur http://localhost:8000"
            echo ""
            echo "Commandes:"
            echo "  docker compose logs -f    # Logs"
            echo "  docker compose down       # Arret"
            echo "  docker compose restart    # Redemarrage"
            ;;
        2)
            echo "Deploiement direct..."
            pip install -r requirements.txt --quiet
            mkdir -p data static/uploads
            echo "Lancement: python run.py"
            python run.py
            ;;
        3)
            echo "Setup production bare-metal..."
            if [ "$(id -u)" -ne 0 ]; then
                echo "Le mode setup necessite les droits root."
                echo "Reessayez avec: sudo $0"
                exit 1
            fi
            bash scripts/setup.sh
            ;;
        *)
            echo "Choix invalide."
            exit 1
            ;;
    esac
else
    echo "Docker non installe. Deploiement direct..."
    pip install -r requirements.txt --quiet
    python run.py
fi
