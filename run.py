import os
from app import create_app

app = create_app()

if __name__ == '__main__':
    from config import HOST, PORT
    debug = os.getenv('APP_ENV', 'development') == 'development'
    print(f"Serveur demarre sur http://{HOST}:{PORT} (debug={debug})")
    app.run(host=HOST, port=PORT, debug=debug)
