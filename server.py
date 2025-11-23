from sys import argv, exit
from socket import socket, AF_INET, SOCK_STREAM, timeout
from os.path import isfile, getsize

MAGIC_NO = 0xFB23
REQUEST_TYPE = 1
RESPONSE_TYPE = 2
STATUS_CODE_NOT_FOUND = 0
STATUS_CODE_FOUND = 1
OK_STATUS = 1
MIN_PORT = 1024
MAX_PORT = 32767
TIMEOUT_SEC = 1.0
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

def receive_exact(sock_object, num_bytes):
    exact_bytes = bytearray()
    while len(exact_bytes) < num_bytes:
        try:
            result = sock_object.recv(num_bytes - len(exact_bytes))
        except timeout:
            raise
        except Exception:
            return None
        if not result:
            return None
        exact_bytes.extend(result)
    return exact_bytes

def parse_header_request(hdr_4):
    magic_num = (hdr_4[0] << 8) | hdr_4[1]
    packet_type = hdr_4[2]
    name_length = hdr_4[3]
    return magic_num, packet_type, name_length

def response_header_build(status, length):
    packet = bytearray(8)
    packet[0] = (MAGIC_NO >> 8) & 0xFF
    packet[1] = MAGIC_NO & 0xFF
    packet[2] = RESPONSE_TYPE
    packet[3] = status & 0xFF
    packet[4] = (length >> 24) & 0xFF
    packet[5] = (length >> 16) & 0xFF
    packet[6] = (length >> 8) & 0xFF
    packet[7] = length & 0xFF
    return packet


def header_request_read(connection_socket):
    try:
        hdr_4 = receive_exact(connection_socket, 4)
    except timeout:
        print("ERROR: Receiving timed out, dropping request")
        return
    if hdr_4 is None:
        print("ERROR: Failed to receive data, dropping request")
        return

    return hdr_4


def request_header_validate(hdr_4):
    magic_num, packet_type, name_length = parse_header_request(hdr_4)
    if magic_num != MAGIC_NO:
        print("ERROR: Received packet magic number is invalid, dropping request")
        return
    if packet_type != REQUEST_TYPE:
        print("ERROR: Received packet is not a file request, dropping request")
        return
    if name_length == 0:
        print("ERROR: Received packet has an empty filename, dropping request")
        return

    return name_length


def read_filename(connection_socket, name_length):
    try:
        name_bytes = receive_exact(connection_socket, name_length)
    except timeout:
        print("ERROR: Receiving timed out, dropping request")
        return
    if name_bytes is None:
        print("ERROR: Failed to receive data, dropping request")
        return
    try:
        return name_bytes.decode("utf-8")
    except UnicodeDecodeError:
        print("ERROR: Received filename cannot be decoded, dropping request")
        return


def send_data_not_found(connection_socket):
    print("File not available")
    header = response_header_build(STATUS_CODE_NOT_FOUND, 0)
    try:
        connection_socket.sendall(header)
    except Exception:
        print("ERROR: Failed to send data, dropping request")
        return
    print("Response sent (0 bytes)")


def send_file_found(connection_socket, filename):
    try:
        file = open(filename, "rb")
    except Exception:
        print("File not available")
        header = response_header_build(STATUS_CODE_NOT_FOUND, 0)
        try:
            connection_socket.sendall(header)
        except Exception:
            print("ERROR: Failed to send data, dropping request")
            return
        print("Response sent (0 bytes)")
        return
    
    try:
        try:
            size = getsize(filename)
        except Exception:
            file.close()
            print("File not available")
            header = response_header_build(STATUS_CODE_NOT_FOUND, 0)
            try:
                connection_socket.sendall(header)
            except Exception:
                print("ERROR: Failed to send data, dropping request")
                return
            print("Response sent (0 bytes)")
            return
        
        print("File successfully read")
        header = response_header_build(OK_STATUS, size)
        connection_socket.sendall(header)

        sent_bytes = 0
        while True:
            binary_chunk = file.read(BUFFER_SIZE)
            if not binary_chunk:
                break
            connection_socket.sendall(binary_chunk)
            sent_bytes += len(binary_chunk)
        
        print(f"Response sent ({sent_bytes} bytes)")
    except Exception:
        print("ERROR: Failed to send data, dropping request")
    finally:
        file.close()


def handle_connection(connection_socket, peer_ip_address):
    connection_socket.settimeout(TIMEOUT_SEC)
    hdr_4 = header_request_read(connection_socket)
    if hdr_4 is None:
        return

    name_length = request_header_validate(hdr_4)
    if name_length is None:
        return

    filename = read_filename(connection_socket, name_length)
    if filename is None:
        return

    print(f"Received file request for '{filename}'")

    if not isfile(filename):
        send_data_not_found(connection_socket)
        return

    send_file_found(connection_socket, filename)


def main():
    if len(argv) != 2:
        print("ERROR: One command line argument required: port")
        exit(1)
    port = validate_port(argv[1])

    print("Server creating socket")
    try:
        server = socket(AF_INET, SOCK_STREAM)
    except Exception:
        print("ERROR: Failed to create socket")
        exit(1)

    print(f"Server binding to port {port}")
    try:
        server.bind(("localhost", port))
    except Exception:
        print("ERROR: Failed to bind socket")
        server.close()
        exit(1)

    print("Server listening")
    try:
        server.listen()
    except Exception:
        print("ERROR: Failed to listen for connections")
        server.close()
        exit(1)

    try:
        while True:
            print("Waiting for connections...")
            try:
                connection_socket, address = server.accept()
            except Exception:
                print("ERROR: Failed to accept connection, dropping request")
                continue
            try:
                print(f"Accepted connection from {address[0]}")
                handle_connection(connection_socket, address[0])
            finally:
                connection_socket.close()
    finally:
        server.close()

if __name__ == "__main__":
    main()
