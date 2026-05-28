# Google Sheet Link:
# https://docs.google.com/spreadsheets/d/1DMqv0nquucc807TI6v_NyUjXvgyJdCAapcc5LmUluP8/edit?gid=0#gid=0

import serial
import serial.tools.list_ports
import time
import threading
from datetime import datetime
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from pushbullet import API

# ===== CONFIGURATION =====
SERVICE_ACCOUNT_FILE = 'food_spoilage_detection.json'
SPREADSHEET_ID = '1DMqv0nquucc807TI6v_NyUjXvgyJdCAapcc5LmUluP8'
BAUD_RATE = 9600
LOG_INTERVAL = 30  # Log to Google Sheets every 30 seconds
PUSHBULLET_TOKEN = "o.3TThykf1EJsP1LBOpwpp7SaBpGcDMCcP"
# =========================

# Global variables
current_food_name = ""
program_running = True
is_typing_food_name = False
last_log_time = 0
latest_sensor_value = 0
latest_status = "UNKNOWN"
readings_count = 0
spoiled_count = 0
arduino_connected = False
warmup_complete = False

def find_arduino_port():
    """Automatically find Arduino port"""
    ports = serial.tools.list_ports.comports()
    for port in ports:
        if 'Arduino' in port.description or 'USB-SERIAL' in port.description or 'CH340' in port.description:
            return port.device
    return None

def setup_google_sheets():
    """Setup Google Sheets connection"""
    print("📡 Connecting to Google Sheets...", end=" ", flush=True)
    try:
        creds = Credentials.from_service_account_file(
            SERVICE_ACCOUNT_FILE,
            scopes=['https://www.googleapis.com/auth/spreadsheets']
        )
        service = build('sheets', 'v4', credentials=creds)
        print("✓")
        return service.spreadsheets()
    except Exception as e:
        print(f"✗\n   Error: {e}")
        exit()

def log_to_sheets(sheet, food_name, sensor_value, status):
    """Write data to Google Sheets and send notification if spoiled"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    values = [[timestamp, food_name, sensor_value, status]]
    body = {'values': values}
    
    try:
        sheet.values().append(
            spreadsheetId=SPREADSHEET_ID,
            range='A1:D1',
            valueInputOption='USER_ENTERED',
            body=body
        ).execute()
        
        # Send notification if food is spoiled (using threshold from Arduino)
        if "SPOILED" in status or sensor_value > 350:
            try:
                api = API()
                api.set_token(PUSHBULLET_TOKEN)
                # Remove newline characters - use spaces or pipes instead
                api.send_note(
                    f"⚠️ ALERT: ❌ {food_name} IS SPOILED! ❌",
                    f"Food Spoilage Detected!\\n\\n{timestamp}\\nValue: {sensor_value}"
                )
                print(f"\n📱 Notification sent to phone!")
            except Exception as notify_error:
                print(f"\n⚠️ Notification error: {notify_error}")
        
        return True
    except Exception as e:
        print(f"\n  ✗ Sheet error: {e}")
        return False

def clear_arduino_lcd(arduino):
    """Send command to clear Arduino LCD"""
    if arduino:
        try:
            arduino.write("CLEAR_LCD\n".encode())
            time.sleep(1)
            if arduino.in_waiting:
                response = arduino.readline().decode('utf-8', errors='ignore').strip()
                print(f"   Arduino response: {response}")
        except Exception as e:
            print(f"   Error clearing LCD: {e}")

def change_food_name():
    """Change food name - pauses printing during input"""
    global current_food_name, is_typing_food_name
    
    is_typing_food_name = True
    print("\n" + "─" * 50)
    new_name = input("🍽️  Change food name: ").strip()
    
    if new_name:
        current_food_name = new_name
        print(f"   ✓ Now monitoring: {current_food_name}")
    else:
        print("   ✗ Name unchanged")
    
    print("─" * 50 + "\n")
    is_typing_food_name = False

def read_arduino_data(arduino):
    """Continuously read data from Arduino in a separate thread"""
    global latest_sensor_value, latest_status, readings_count, spoiled_count, warmup_complete, is_typing_food_name, program_running
    
    while program_running:
        try:
            if arduino and arduino.in_waiting > 0:
                line = arduino.readline().decode('utf-8', errors='ignore').strip()
                
                if line:
                    # Handle warmup messages
                    if line.startswith("WARMUP:"):
                        warmup_seconds = line.split(":")[1]
                        if not is_typing_food_name:
                            print(f"\r🔥 Warming up: {warmup_seconds}/30 seconds", end="", flush=True)
                    
                    elif line == "READY":
                        warmup_complete = True
                        print("\n✅ Sensor ready! Starting monitoring...\n")
                    
                    # Handle sensor data
                    elif line.startswith("DATA:"):
                        parts = line.split(":")[1].split(",")
                        if len(parts) == 2:
                            latest_sensor_value = int(parts[0])
                            latest_status = parts[1]
                            
                            if "SPOILED" in latest_status:
                                spoiled_count += 1
                            readings_count += 1
                            
                            # Display real-time status (updates every second)
                            if not is_typing_food_name and warmup_complete:
                                icon = "🔴" if "SPOILED" in latest_status else "🟢" if latest_status == "FRESH" else "🟡"
                                # This line updates the display every second
                                print(f"\r{icon} {latest_sensor_value:4d} | {latest_status.replace('_', ' '):15} | {current_food_name[:20]:20} | {datetime.now().strftime('%H:%M:%S')}    ", end="", flush=True)
                    
                    elif line == "LCD_CLEARED":
                        print("\n✅ LCD cleared on Arduino")
                        
        except Exception as e:
            print(f"\n⚠️ Error reading from Arduino: {e}")
            time.sleep(0.1)
        
        time.sleep(0.01)  # Small delay to prevent CPU overuse

def keyboard_listener():
    """Listen for keyboard commands"""
    global program_running
    try:
        import keyboard
        while program_running:
            try:
                if keyboard.is_pressed('c'):
                    change_food_name()
                    time.sleep(0.5)
                elif keyboard.is_pressed('t'):
                    program_running = False
                    break
                time.sleep(0.1)
            except:
                pass
    except:
        # Fallback for systems without keyboard module
        while program_running:
            cmd = input("\nPress 'c' to change food name or 't' to stop: ")
            if cmd.lower() == 'c':
                change_food_name()
            elif cmd.lower() == 't':
                program_running = False
                break

def main():
    global program_running, last_log_time, latest_sensor_value, latest_status
    global readings_count, spoiled_count, current_food_name, arduino_connected, warmup_complete
    
    # Display header
    print("\n" * 2)
    print("╔" + "═" * 60 + "╗")
    print("║" + " " * 15 + "🍽️  FOOD SPOILAGE MONITOR  🍽️" + " " * 15 + "║")
    print("╚" + "═" * 60 + "╝")
    
    # Get food name
    print("\n📝 Food Setup")
    current_food_name = input("   Enter food name: ").strip()
    while not current_food_name:
        current_food_name = input("   Please enter food name: ").strip()
    
    # Setup Google Sheets
    sheet = setup_google_sheets()
    
    # Connect to Arduino
    print("🔌 Connecting to Arduino...", end=" ", flush=True)
    arduino_port = find_arduino_port()
    
    if not arduino_port:
        ports = serial.tools.list_ports.comports()
        if ports:
            print("\n   Available ports:")
            for port in ports:
                print(f"     - {port.device}: {port.description}")
            arduino_port = input("   Enter port manually: ").strip()
        else:
            print("✗\n   No ports found!")
            return
    
    arduino = None
    try:
        arduino = serial.Serial(arduino_port, BAUD_RATE, timeout=1)
        time.sleep(2)
        arduino.reset_input_buffer()
        print("✓")
        arduino_connected = True
    except Exception as e:
        print(f"✗\n   Failed to connect: {e}")
        return
    
    # Display controls
    print("\n" + "─" * 60)
    print(f"🎯 Monitoring: {current_food_name}")
    print(f"⏱️  Logging: Every {LOG_INTERVAL}s to Google Sheets")
    print(f"📱 Notifications: Pushbullet enabled for spoiled food")
    print(f"📊 Display: Real-time updates every second")
    print("⌨️  Controls: [c] Change food name | [t] Stop program")
    print("─" * 60 + "\n")
    
    print("⏳ Waiting for Arduino to warm up (30 seconds)...")
    
    # Start Arduino data reading thread
    arduino_thread = threading.Thread(target=read_arduino_data, args=(arduino,), daemon=True)
    arduino_thread.start()
    
    # Start keyboard listener thread
    keyboard_thread = threading.Thread(target=keyboard_listener, daemon=True)
    keyboard_thread.start()
    
    last_log_time = time.time()
    
    try:
        # Main loop for logging to Google Sheets only
        while program_running:
            current_time = time.time()
            
            # ONLY log to Google Sheets at intervals - NO display printing here
            if warmup_complete and current_time - last_log_time >= LOG_INTERVAL:
                if latest_status != "UNKNOWN" and current_food_name:
                    # Log to sheets (this will print its own confirmation message)
                    display_status = latest_status.replace('_', ' ')
                    if log_to_sheets(sheet, current_food_name, latest_sensor_value, display_status):
                        # Just print a single line confirmation without disturbing the real-time display
                        print(f"\n💾 Data logged to Google Sheets at {datetime.now().strftime('%H:%M:%S')}")
                        # Reprint the current sensor reading to restore the display line
                        icon = "🔴" if "SPOILED" in latest_status else "🟢" if latest_status == "FRESH" else "🟡"
                        print(f"{icon} {latest_sensor_value:4d} | {display_status:15} | {current_food_name[:20]:20} | {datetime.now().strftime('%H:%M:%S')}    ", end="", flush=True)
                    last_log_time = current_time
                elif latest_status == "UNKNOWN":
                    if not is_typing_food_name:
                        # Only show waiting message if no data for a while
                        if current_time - last_log_time > LOG_INTERVAL + 5:
                            print("\r⏳ Waiting for sensor data...    ", end="", flush=True)
                    last_log_time = current_time
            
            # Small delay to prevent CPU overuse
            time.sleep(0.1)
    
    except KeyboardInterrupt:
        print("\n\n⚠️ Keyboard interrupt received")
    finally:
        # Clean shutdown
        print("\n\n" + "─" * 60)
        print("🛑 Shutting down...")
        
        program_running = False
        time.sleep(1)
        
        if arduino_connected and arduino:
            clear_arduino_lcd(arduino)
            arduino.close()
        
        if readings_count > 0:
            percentage = int(spoiled_count / readings_count * 100)
            print(f"📊 Summary: {spoiled_count}/{readings_count} readings showed spoilage ({percentage}%)")
        else:
            print("📊 Summary: No readings received")
        
        print("─" * 60)
        print("👋 Goodbye!\n")

if __name__ == "__main__":
    main()