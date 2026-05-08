from app import create_app

app = create_app()

if __name__ == '__main__':
    from config import HOST, PORT
    print(f"Serveur demarre sur http://{HOST}:{PORT}")
    app.run(host=HOST, port=PORT, debug=True)
