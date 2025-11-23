from sys import argv, exit
from socket import socket, AF_INET, SOCK_STREAM, getaddrinfo, timeout
from os.path import exists
from os import remove


MAGIC_NO = 0xFB23
TYPE = 0x01                   
RESPONSE_TYPE = 0x02           
STATUS_CODE_NOT_FOUND = 0
OK_STATUS = 1
TIMEOUT_SEC = 1.0
MIN_PORT = 1024
MAX_PORT = 32767
MAX_NAME_LENGTH = 255
BUFFER_SIZE = 4096


def validate_port(value):
    try:
        port = int(value)
    except ValueError:
        print(f"ERROR: The value '{value}' is not an integer")
        exit(1)
    if port < MIN_PORT or port > MAX_PORT:
        print(f"ERROR: The value '{value}' is not an integer between {MIN_PORT} and {MAX_PORT}")
        exit(1)
    return port


def receive_all(connected_sock, length):
    received_bytes = bytearray()
    while len(received_bytes) < length:
        chunk = connected_sock.recv(length - len(received_bytes))
        if not chunk:
            return None
        received_bytes.extend(chunk)
    
    return received_bytes


def build_packet_request(name_bytes):
    packet = bytearray(4 + len(name_bytes))
    packet[0] = (MAGIC_NO >> 8) & 0xFF
    packet[1] = MAGIC_NO & 0xFF
    packet[2] = TYPE
    packet[3] = len(name_bytes)
    packet[4:] = name_bytes
    
    return packet


def parse_header_response(header):
    magic_num = (header[0] << 8) | header[1]
    packet_type = header[2]
    status = header[3]
    length = (header[4] << 24) | (header[5] << 16) | (header[6] << 8) | header[7]
    return magic_num, packet_type, status, length


def parse_client():
    if len(argv) != 5:
        print("ERROR: Four command line arguments required: host, port, req-file, and dest-file")
        exit(1)
    host, port_string, requested_name, dest_name = argv[1], argv[2], argv[3], argv[4]
    port = validate_port(port_string)
    return host, port, requested_name, dest_name


def validate_names(requested_name, dest_name):
    requested_bytes = requested_name.encode("utf-8")
    if not requested_bytes:
        print("ERROR: The requested filename is too short")
        exit(1)
    if len(requested_bytes) > MAX_NAME_LENGTH:
        print(f"ERROR: The requested filename is too long ({len(requested_bytes)} bytes)")
        exit(1)
    dest_bytes = dest_name.encode("utf-8")
    if not dest_bytes:
        print("ERROR: The destination filename is too short")
        exit(1)
    if len(dest_bytes) > MAX_NAME_LENGTH:
        print(f"ERROR: The destination filename is too long ({len(dest_bytes)} bytes)")
        exit(1)
    if exists(dest_name):
        print(f"ERROR: The destination file '{dest_name}' already exists")
        exit(1)
    return requested_bytes


def resolve_address(host, port):
    try:
        info = getaddrinfo(host, port, AF_INET, SOCK_STREAM)[0]
    except Exception:
        print("ERROR: Hostname cannot be resolved")
        exit(1)
    address_family, sock_type, protocol, _, sa = info
    return address_family, sock_type, protocol, sa


def create_and_connect(address_family, sock_type, protocol, sa, req_name):
    print("Creating socket")
    try:
        sock = socket(address_family, sock_type, protocol)
    except Exception:
        print("ERROR: Failed to create socket")
        exit(1)
    sock.settimeout(TIMEOUT_SEC)
    print(f"Connecting to {sa[0]}:{sa[1]}")
    try:
        sock.connect(sa)
    except Exception:
        print("ERROR: Failed to connect to server")
        sock.close()
        exit(1)
    print(f"Connected, requesting file '{req_name}'")
    return sock


def send_request_and_get_header(connected_sock, requested_bytes):
    packet = build_packet_request(requested_bytes)
    try:
        connected_sock.sendall(packet)
    except Exception:
        print("ERROR: Failed to send data")
        connected_sock.close()
        exit(1)
    try:
        header = receive_all(connected_sock, 8)
        if header is None:
            raise timeout
    except timeout:
        print("ERROR: Receiving timed out")
        connected_sock.close()
        exit(1)
    except Exception:
        print("ERROR: Failed to receive data")
        connected_sock.close()
        exit(1)
    return header


def handle_response_header(connected_sock, header):
    magic_num, packet_type, status, length = parse_header_response(header)
    if magic_num != MAGIC_NO:
        print("ERROR: Received packet magic number is invalid")
        connected_sock.close()
        exit(1)
    if packet_type != RESPONSE_TYPE:
        print("ERROR: Received packet is not a file response")
        connected_sock.close()
        exit(1)
    if status not in (STATUS_CODE_NOT_FOUND, OK_STATUS):
        print("ERROR: Received packet has an invalid status code")
        connected_sock.close()
        exit(1)
    if status == STATUS_CODE_NOT_FOUND:
        print("ERROR: The server was unable to locate requested file")
        connected_sock.close()
        exit(1)
    return length


def receive_file(connected_sock, expected_bytes, dest_name):
    print(f"Saving received file as '{dest_name}'")
    try:
        file = open(dest_name, "wb")
    except Exception:
        print("ERROR: Failed to write to file")
        connected_sock.close()
        exit(1)

    received_bytes = 0
    while True:
        try:
            chunk = connected_sock.recv(BUFFER_SIZE)
        except timeout:
            print("ERROR: Receiving timed out")
            file.close()
            remove(dest_name)
            connected_sock.close()
            exit(1)
        except Exception:
            print("ERROR: Failed to receive data")
            file.close()
            remove(dest_name)
            connected_sock.close()
            exit(1)

        if not chunk:  
            break

        received_bytes += len(chunk)
        print(f"Received {received_bytes}/{expected_bytes} bytes...")

        try:
            file.write(chunk)
        except Exception:
            print("ERROR: Failed to write to file")
            file.close()
            remove(dest_name)
            connected_sock.close()
            exit(1)

        if received_bytes >= expected_bytes:
            break

    file.close()

    if received_bytes != expected_bytes:
        print("ERROR: Received an unexpected number of bytes")
        remove(dest_name)
        connected_sock.close()
        exit(1)

    print("File received successfully")


def main():
    host, port, req_name, dest_name = parse_client()
    req_bytes = validate_names(req_name, dest_name)
    address_family, sock_type, protocol, sa = resolve_address(host, port)
    connected_sock = create_and_connect(address_family, sock_type, protocol, sa, req_name)
    header = send_request_and_get_header(connected_sock, req_bytes)
    data_len = handle_response_header(connected_sock, header)
    receive_file(connected_sock, data_len, dest_name)
    connected_sock.close()


if __name__ == "__main__":
    main()
