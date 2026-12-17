"""Loopback SMTP receiver and inspection API for synthetic local mail."""

import json
import os
from email import policy
from email.parser import BytesParser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Lock, Thread

messages = {}
mail_lock = Lock()
mail_file = (
    Path(os.environ.get("CAMPUS_LOCAL_DATA_DIR", os.environ["CAMPUS_LOCAL_DIR"]))
    / "mail.json"
)


class SMTPHandler(StreamRequestHandler):
    def reply(self, data):
        self.wfile.write(data + b"\r\n")

    def handle(self):
        self.request.settimeout(5)
        recipient = None
        self.reply(b"220 campus.test local mailbox")
        while line := self.rfile.readline(8192):
            command, _, args = line.rstrip(b"\r\n").partition(b" ")
            command = command.upper()
            if command in (b"EHLO", b"HELO", b"MAIL", b"NOOP", b"RSET"):
                self.reply(b"250 campus.test")
            elif command == b"RCPT" and args.lower().endswith(b"@campus.test>"):
                recipient = args.decode("ascii").partition(":")[2].strip("<>")
                self.reply(b"250 recipient accepted")
            elif command == b"DATA" and recipient:
                self.reply(b"354 end with a dot")
                raw = bytearray()
                while data := self.rfile.readline(8192):
                    if data in (b".\r\n", b".\n"):
                        parsed = BytesParser(policy=policy.default).parsebytes(raw)
                        key = parsed.get("Message-ID")
                        if not key:
                            self.reply(b"554 Message-ID required")
                            break
                        with mail_lock:
                            messages[key] = {
                                "to": recipient,
                                "subject": str(parsed["Subject"]),
                                "body": parsed.get_body().get_content(),
                            }
                            pending = mail_file.with_suffix(".pending")
                            pending.write_text(json.dumps(messages, ensure_ascii=False))
                            pending.replace(mail_file)
                        self.reply(b"250 stored")
                        recipient = None
                        break
                    raw.extend(data[1:] if data.startswith(b"..") else data)
                    if len(raw) > 65536:
                        return
            elif command == b"QUIT":
                self.reply(b"221 closing")
                return
            else:
                self.reply(b"550 unsupported command or address")


class Inbox(BaseHTTPRequestHandler):
    def do_GET(self):
        with mail_lock:
            rows = list(reversed(messages.values()))
        if self.path == "/api/messages":
            kind = "application/json"
            body = json.dumps(rows, ensure_ascii=False)
        elif self.path == "/":
            kind = "text/html; charset=utf-8"
            items = "".join(
                "<article><h2>"
                + escape(row["subject"])
                + "</h2><p>"
                + escape(row["to"])
                + "</p><p>"
                + escape(row["body"])
                + "</p></article>"
                for row in rows
            )
            body = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>校园邮箱</title>'
            body += "<h1>校园演示邮箱</h1>" + (items or "<p>暂无邮件</p>") + "</html>"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Security-Policy", "default-src 'none'")
        self.end_headers()
        self.wfile.write(body.encode())


if __name__ == "__main__":
    if mail_file.exists():
        messages.update(json.loads(mail_file.read_text()))
    ThreadingTCPServer.allow_reuse_address = True
    smtp_port = int(os.environ.get("CAMPUS_LOCAL_SMTP_PORT", "1025"))
    mail_port = int(os.environ.get("CAMPUS_LOCAL_MAIL_PORT", "8025"))
    with ThreadingTCPServer(("127.0.0.1", smtp_port), SMTPHandler) as smtp:
        Thread(target=smtp.serve_forever, daemon=True).start()
        with ThreadingHTTPServer(("127.0.0.1", mail_port), Inbox) as inbox:
            inbox.serve_forever()
