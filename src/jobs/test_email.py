"""Check the [smtp] settings step by step and (optionally) send a test e-mail.

    python -m src.jobs.test_email                    # connect + log in only
    python -m src.jobs.test_email you@gmail.com      # also send a test message
"""
import smtplib
import socket
import ssl
import sys

from src.config.settings import CONFIG_FILE, load_settings
from src.services.notification_service import EmailSender, explain_smtp_error


def _probe(host: str, port: int) -> None:
    """Show who actually answers on this port: Gmail, or something in between (antivirus, proxy, VPN)."""
    try:
        sock = socket.create_connection((host, port), timeout=10)
    except Exception as exc:
        print(f"  [probe] cannot connect: {exc}")
        return
    with sock:
        ip = sock.getpeername()[0]
        import ipaddress
        addr = ipaddress.ip_address(ip.split("%")[0])
        local = addr.is_private or addr.is_loopback
        print(f"  [probe] connected to IP {ip}" + ("  <-- a LOCAL/PRIVATE address: a proxy, VPN or antivirus is intercepting!" if local else ""))
        try:
            if port == 465:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                tls = ctx.wrap_socket(sock, server_hostname=host)
                cert = tls.getpeercert(binary_form=True)
                issuer = "?"
                try:  # decode issuer without verification
                    from cryptography import x509
                    issuer = x509.load_der_x509_certificate(cert).issuer.rfc4514_string()
                except Exception:
                    pass
                print(f"  [probe] TLS certificate issuer: {issuer}")
                if issuer != "?" and "Google" not in issuer:
                    print("          <-- NOT a Google certificate: antivirus/proxy is intercepting encrypted traffic!")
                tls.settimeout(10)
                greeting = tls.recv(200)
            else:
                sock.settimeout(10)
                greeting = sock.recv(200)
            if greeting:
                print(f"  [probe] server greeting: {greeting.decode(errors='replace').strip()[:100]}")
                if b"gsmtp" not in greeting and b"Google" not in greeting:
                    print("          <-- this is not Gmail's greeting (Gmail says '... ESMTP ... gsmtp')")
            else:
                print("  [probe] the connection was closed before the server said anything "
                      "-> something on this computer or network is cutting SMTP off.")
        except socket.timeout:
            print("  [probe] no greeting within 10 s -> the port is being held open but blocked.")
        except Exception as exc:
            print(f"  [probe] {type(exc).__name__}: {exc}")


def _try_port(sender: EmailSender, host: str, port: int) -> bool:
    print(f"\n--- Port {port} ({'implicit TLS' if port == 465 else 'STARTTLS' if sender.s.use_tls else 'plain'})")
    try:
        socket.create_connection((host, port), timeout=10).close()
        print("  [ok] TCP connection")
    except Exception as exc:
        print(f"  [FAIL] TCP connection: {explain_smtp_error(exc, host, port)}")
        return False
    try:
        sender._deliver(port)
        print("  [ok] TLS + login")
        return True
    except Exception as exc:
        print(f"  [FAIL] {type(exc).__name__}: {exc}")
        print(f"         -> {explain_smtp_error(exc, host, port)}")
        _probe(host, port)
        return False


def main() -> int:
    s = load_settings().smtp
    print(f"Config file : {CONFIG_FILE}")
    if not s.enabled:
        print("[smtp] host is empty -> e-mail is disabled. Fill in config.ini first.")
        return 1
    pwd = s.password or ""
    print(f"host        : {s.host!r}\nport        : {s.port}\nuse_tls     : {s.use_tls}")
    print(f"username    : {s.username!r}\nsender      : {s.sender!r}")
    print(f"password    : {len(pwd.replace(' ', ''))} characters" + (" (contains spaces - they are removed for Gmail)" if " " in pwd else ""))
    if "gmail" in s.host.lower() and len(pwd.replace(" ", "")) != 16:
        print("  [warn] Gmail App Passwords are exactly 16 letters. Are you using your normal Gmail password?\n"
              "         Create one at https://myaccount.google.com/apppasswords (2-Step Verification must be on).")
    if s.host != s.host.strip() or " " in s.host:
        print("  [warn] host contains spaces")

    try:
        socket.getaddrinfo(s.host, s.port)
        print("  [ok] DNS lookup")
    except Exception as exc:
        print(f"  [FAIL] DNS lookup: {explain_smtp_error(exc, s.host, s.port)}")
        return 1

    sender = EmailSender(s)
    ports = [s.port] + ([465] if s.port != 465 else [587])
    working = next((p for p in ports if _try_port(sender, s.host, p)), None)
    if working is None:
        print("\nNo port works. Most likely causes: antivirus mail scanning or a network that blocks SMTP.\n"
              "Try: disable the antivirus 'Mail Shield' / e-mail protection, or connect through a phone hotspot.")
        return 1
    if working != s.port:
        print(f"\n==> Port {working} works but {s.port} does not. Put  port = {working}  in config.ini.")
    else:
        print(f"\n==> SMTP settings are OK (port {working}).")

    if len(sys.argv) > 1:
        to = sys.argv[1]
        sender.send(to, "[LMS] Test e-mail", "This is a test e-mail from the Library Management System (LMS).")
        print(f"Test e-mail sent to {to}. Check the inbox (and the Spam folder).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
