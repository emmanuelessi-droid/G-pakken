#!/bin/bash
# Script de deploiement pour Maison Pakken

echo "============================================"
echo "  Maison Pakken - Deploiement"
echo "============================================"
echo ""

# Verifier si Docker est installe
if command -v docker &> /dev/null; then
    echo "Mode de deploiement:"
    echo "1. Docker (recommande)"
    echo "2. Direct Python"
    echo ""
    read -p "Choix [1-2]: " choice

    case $choice in
        1)
            echo "Deploiement avec Docker..."
            docker compose up -d --build
            echo ""
            echo "Application disponible sur: http://localhost:8000"
            echo ""
            echo "Commandes utiles:"
            echo "  docker compose logs -f    # Voir les logs"
            echo "  docker compose down       # Arreter"
            echo "  docker compose restart    # Redemarrer"
            ;;
        2)
            echo "Deploiement direct..."
            pip install -r requirements.txt
            mkdir -p data static/uploads
            python app.py &
            echo "PID: $!"
            ;;
        *)
            echo "Choix invalide"
            ;;
    esac
else
    echo "Docker non installe. Deploiement direct..."
    pip install -r requirements.txt
    mkdir -p data static/uploads
    python app.py &
fi
