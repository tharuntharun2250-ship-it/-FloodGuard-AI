
import server

if __name__ == "__main__":
    server.load_local_environment()
    address = ("127.0.0.1", 8787)
    with server.ThreadingHTTPServer(address, server.RequestHandler) as http:
        print("FloodGuard AI backend: http://127.0.0.1:8787")
        print("Live AI predictions remain disabled.")
        http.serve_forever()
