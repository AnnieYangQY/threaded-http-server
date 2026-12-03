import socket
import threading
import os
import sys
import time
import logging
from datetime import datetime, timezone
from urllib.parse import unquote



HOST = "127.0.0.1"
PORT = 8080
BUFFER_SIZE = 4096
KEEP_ALIVE_TIMEOUT = 30  

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_ROOT = os.path.join(BASE_DIR, "htdocs")
LOG_DIR = os.path.join(BASE_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "access.log")



os.makedirs(LOG_DIR, exist_ok=True)

logger = logging.getLogger("webserver")
logger.setLevel(logging.INFO)

formatter = logging.Formatter("%(asctime)s | %(message)s",
                              datefmt="%Y-%m-%d %H:%M:%S")

console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(formatter)
logger.addHandler(console_handler)

file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
file_handler.setFormatter(formatter)
logger.addHandler(file_handler)



MIME_TYPES = {
    ".html": "text/html",
    ".htm": "text/html",
    ".txt": "text/plain",
    ".css": "text/css",
    ".js": "application/javascript",
    ".json": "application/json",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
}


STATUS_TABLE = {
    200: "OK",
    304: "Not Modified",
    400: "Bad Request",
    403: "Forbidden",
    404: "Not Found",
}


def get_mime_type(path):
    """get mime type from file extension"""
    ext = os.path.splitext(path)[1].lower()
    return MIME_TYPES.get(ext, "application/octet-stream")


def format_http_date(ts):
    """convert timestamp to HTTP date format like 'Thu, 09 Apr 2026 14:05:11 GMT'"""
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    return dt.strftime("%a, %d %b %Y %H:%M:%S GMT")


def parse_http_date(s):
    """try to parse HTTP date string, return timestamp or None"""
    fmts = [
        "%a, %d %b %Y %H:%M:%S GMT",
        "%A, %d-%b-%y %H:%M:%S GMT",
        "%a %b %d %H:%M:%S %Y",
    ]
    for f in fmts:
        try:
            dt = datetime.strptime(s, f).replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            pass
    return None




def recv_request(conn):
    """read bytes from socket until we get the full HTTP header (ends with \\r\\n\\r\\n)
    returns None if client disconnected"""
    data = b""
    while True:
        try:
            chunk = conn.recv(BUFFER_SIZE)
        except (socket.timeout, OSError):
            return None
        if not chunk:
            return data if data else None
        data += chunk
        if b"\r\n\r\n" in data:
            return data
        if len(data) > 1024 * 1024:
            return data


def parse_request(raw):
    """parse raw HTTP request bytes into a dict
    returns None if the request is malformed (=> 400)"""
    try:
        end = raw.find(b"\r\n\r\n")
        if end == -1:
            return None

        header_part = raw[:end].decode("iso-8859-1")
        lines = header_part.split("\r\n")
        if not lines:
            return None

        
        parts = lines[0].split()
        if len(parts) != 3:
            return None
        method, path, version = parts
        if not version.startswith("HTTP/"):
            return None

   
        headers = {}
        for line in lines[1:]:
            pos = line.find(":")
            if pos == -1:
                continue
            key = line[:pos].strip().lower()
            val = line[pos + 1:].strip()
            headers[key] = val

        return {
            "method": method.upper(),
            "path": path,
            "version": version,
            "headers": headers,
        }
    except Exception:
        return None




def resolve_path(url_path):
    """map URL path to actual file path under WEB_ROOT
    returns (filepath, status_code) where status_code is 200, 403, or 404"""


    clean = unquote(url_path.split("?")[0].split("#")[0])
    rel = clean.lstrip("/")
    filepath = os.path.normpath(os.path.join(WEB_ROOT, rel))
    web_root_norm = os.path.normpath(WEB_ROOT)

  
    # Use commonpath instead of prefix matching to prevent path prefix bypass.
    if os.path.commonpath([web_root_norm, filepath]) != web_root_norm:
        return filepath, 403

    if os.path.isdir(filepath):
        filepath = os.path.join(filepath, "index.html")

    if not os.path.isfile(filepath):
        return filepath, 404


    if not os.access(filepath, os.R_OK):
        return filepath, 403

    return filepath, 200




def send_error(conn, code, close=True):
    """send an error response (400/403/404) with simple HTML body"""
    reason = STATUS_TABLE.get(code, "Error")
    body = (f"<html><head><title>{code} {reason}</title></head>"
            f"<body><h1>{code} {reason}</h1></body></html>").encode("utf-8")

    resp = f"HTTP/1.1 {code} {reason}\r\n"
    resp += f"Date: {format_http_date(time.time())}\r\n"
    resp += f"Content-Type: text/html; charset=utf-8\r\n"
    resp += f"Content-Length: {len(body)}\r\n"
    resp += f"Connection: {'close' if close else 'keep-alive'}\r\n"
    resp += "\r\n"

    try:
        conn.sendall(resp.encode("iso-8859-1") + body)
    except OSError:
        pass


def send_response(conn, filepath, method, req_headers, close):
    """send 200 or 304 response for a valid file.
    handles Last-Modified, If-Modified-Since, and HEAD method.
    returns (status_code, reason_phrase)"""

    mtime = os.stat(filepath).st_mtime
    last_mod_str = format_http_date(mtime)


    ims = req_headers.get("if-modified-since")
    if ims:
        ims_time = parse_http_date(ims)
        if ims_time is not None and int(mtime) <= int(ims_time):

            resp = "HTTP/1.1 304 Not Modified\r\n"
            resp += f"Date: {format_http_date(time.time())}\r\n"
            resp += f"Last-Modified: {last_mod_str}\r\n"
            resp += f"Connection: {'close' if close else 'keep-alive'}\r\n"
            resp += "\r\n"
            try:
                conn.sendall(resp.encode("iso-8859-1"))
            except OSError:
                return 404, "Not Found"
            return 304, "Not Modified"

    
    mime = get_mime_type(filepath)
    with open(filepath, "rb") as f:
        body = f.read()

    resp = "HTTP/1.1 200 OK\r\n"
    resp += f"Date: {format_http_date(time.time())}\r\n"
    resp += f"Content-Type: {mime}\r\n"
    resp += f"Content-Length: {len(body)}\r\n"
    resp += f"Last-Modified: {last_mod_str}\r\n"
    resp += f"Connection: {'close' if close else 'keep-alive'}\r\n"
    resp += "\r\n"

    header_bytes = resp.encode("iso-8859-1")

    try:
        if method == "HEAD":
            conn.sendall(header_bytes)
        else:
            conn.sendall(header_bytes + body)
    except OSError:
        return 404, "Not Found"

    return 200, "OK"




def handle_client(conn, addr):
    """handle one TCP connection (may have multiple requests if keep-alive)"""
    client_ip = addr[0]
    client_port = addr[1]
    logger.info("Connection from %s:%s", client_ip, client_port)

    try:
        keep_alive = True
        while keep_alive:
            conn.settimeout(KEEP_ALIVE_TIMEOUT)


            raw = recv_request(conn)
            if raw is None:
                break

            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

   
            print(f"\n{'=' * 60}")
            print(f"[{now}] Request from {client_ip}:{client_port}")
            print("=" * 60)
            print(raw.decode("iso-8859-1", errors="replace"))

       
            req = parse_request(raw)

            if req is None:
       
                send_error(conn, 400)
                logger.info("%s | %s | %s | 400 Bad Request",
                            client_ip, now, "(malformed request)")
                break

            method = req["method"]
            path = req["path"]
            headers = req["headers"]

 
            conn_val = headers.get("connection", "").lower()
            if req["version"] == "HTTP/1.1":
                close = (conn_val == "close")
            else:
                close = (conn_val != "keep-alive")
            keep_alive = not close

   
            if method not in ("GET", "HEAD"):
                send_error(conn, 400, close)
                logger.info("%s | %s | %s %s | 400 Bad Request",
                            client_ip, now, method, path)
                if close:
                    break
                continue

  
            filepath, status = resolve_path(path)

            if status == 403:
                send_error(conn, 403, close)
                logger.info("%s | %s | %s %s | 403 Forbidden",
                            client_ip, now, method, path)
                if close:
                    break
                continue

            if status == 404:
                send_error(conn, 404, close)
                logger.info("%s | %s | %s %s | 404 Not Found",
                            client_ip, now, method, path)
                if close:
                    break
                continue

     
            try:
                code, reason = send_response(conn, filepath, method,
                                             headers, close)
            except OSError:
               
                send_error(conn, 404, close)
                logger.info("%s | %s | %s %s | 404 Not Found",
                            client_ip, now, method, path)
                if close:
                    break
                continue

            logger.info("%s | %s | %s %s | %d %s",
                        client_ip, now, method, path, code, reason)

            if close:
                break

    except Exception as e:
        logger.error("Error with %s:%s - %s", client_ip, client_port, e)
    finally:
        try:
            conn.close()
        except OSError:
            pass
        logger.info("Connection closed: %s:%s", client_ip, client_port)




def main():

    host = HOST
    port = PORT
    if len(sys.argv) >= 2:
        port = int(sys.argv[1])
    if len(sys.argv) >= 3:
        host = sys.argv[2]

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(5)

    logger.info("Server started on http://%s:%d", host, port)
    logger.info("Serving files from %s", WEB_ROOT)
    logger.info("Press Ctrl+C to stop.\n")

    try:
        while True:
            conn, addr = server.accept()
            t = threading.Thread(target=handle_client, args=(conn, addr))
            t.daemon = True
            t.start()
    except KeyboardInterrupt:
        print("\nServer shutting down...")
    finally:
        server.close()


if __name__ == "__main__":
    main()
