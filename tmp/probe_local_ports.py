import socket

ports = [3001, 8210, 8801, 8209, 8900, 8910, 9010, 8700, 8829]
for p in ports:
    s = socket.socket()
    s.settimeout(1.5)
    try:
        s.connect(("127.0.0.1", p))
        print(f"{p} open")
    except OSError:
        print(f"{p} closed")
    finally:
        s.close()
