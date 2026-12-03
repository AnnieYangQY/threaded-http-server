<div align="center">

# Multi-threaded HTTP Web Server

**A small socket-based server that explores how HTTP works under the hood.**

`Python · TCP sockets · Concurrent connections`

[Features](#features) · [Run](#run) · [Design](#design)

</div>

---

An educational static web server built from Python's standard-library sockets. Each accepted TCP connection is handled by a separate daemon thread. The project explores HTTP request parsing, response headers, conditional requests, persistent connections and access logging without using a high-level HTTP server framework.

![Diagram of a client request passing through the accept loop and connection worker to static files](server-architecture.svg)

<p align="center"><sub>One connection, one worker · built with Python standard-library sockets</sub></p>

## Features

- Serves static HTML, text, images and other files from `htdocs/`; directory requests look for `index.html`.
- Supports GET and HEAD; successful HEAD responses contain headers without a body.
- Implements 200, 304, 400, 403 and 404 responses.
- Sends `Last-Modified` and handles `If-Modified-Since` conditional requests.
- Supports HTTP/1.1 persistent connections and `Connection: close`, with a 30-second idle timeout.
- Logs requests to the console and `logs/access.log`, which is created at startup.

## Run

Python 3.9 or later is required; no third-party packages are needed.

```bash
python3 server.py                # 127.0.0.1:8080
python3 server.py 9000           # 127.0.0.1:9000
python3 server.py 9000 0.0.0.0  # listen on all interfaces
```

Open `http://127.0.0.1:8080/` or run the following in another terminal. Stop the server with Ctrl+C.

```bash
curl -i http://127.0.0.1:8080/hello.txt
curl -I http://127.0.0.1:8080/sample.svg
curl -i http://127.0.0.1:8080/missing.txt
curl -i -H 'If-Modified-Since: Thu, 01 Jan 2099 00:00:00 GMT' http://127.0.0.1:8080/hello.txt
```

The expected statuses are 200, 200, 404 and 304 respectively. The response to a successful HEAD has no body. A malformed request or unsupported method returns 400; a traversal outside the document root returns 403. Access logs contain client addresses and request paths; generated logs are excluded from version control.

## Design

The accept loop dispatches a worker per connection. A worker reads a header block, parses the request, resolves the path under the document root, and sends a response. For keep-alive it handles subsequent requests on the same connection. The implementation selects MIME types by file extension and compares file modification time with the request's conditional date.

## Scope and limitations

This is a coursework-scale demonstration, not a production server. It has no TLS, request-body processing, POST, rate limiting or bounded thread pool. It does not correctly buffer pipelined requests, and error responses to HEAD can include a body. Its path check is lexical and does not prevent a symlink inside `htdocs/` from pointing outside the document root. Keep it on a trusted local interface and avoid serving sensitive files. Large files are read fully into memory.
