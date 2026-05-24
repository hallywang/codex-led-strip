import CoreBluetooth
import Foundation

final class Scanner: NSObject, CBCentralManagerDelegate {
    private var central: CBCentralManager!
    private let nameFilter: String
    private let timeout: TimeInterval
    private let logPath: String
    private var lines: [String] = []
    private var seen: Set<UUID> = []

    init(nameFilter: String, timeout: TimeInterval, logPath: String) {
        self.nameFilter = nameFilter.lowercased()
        self.timeout = timeout
        self.logPath = logPath
        super.init()
        self.central = CBCentralManager(delegate: self, queue: DispatchQueue.main)
        DispatchQueue.main.asyncAfter(deadline: .now() + timeout + 5) {
            self.finish(exitCode: self.seen.isEmpty ? 6 : 0)
        }
    }

    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        switch central.state {
        case .poweredOn:
            append("Scanning for BLE devices matching '\(nameFilter)' for \(Int(timeout))s...")
            central.scanForPeripherals(withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: false])
            DispatchQueue.main.asyncAfter(deadline: .now() + timeout) {
                self.finish(exitCode: self.seen.isEmpty ? 2 : 0)
            }
        case .unauthorized:
            append("Bluetooth permission is not authorized for BleScan.app. Enable it in System Settings > Privacy & Security > Bluetooth.")
            finish(exitCode: 3)
        case .poweredOff:
            append("Bluetooth is powered off.")
            finish(exitCode: 4)
        case .unsupported:
            append("Bluetooth LE is unsupported on this Mac.")
            finish(exitCode: 5)
        default:
            append("Waiting for Bluetooth state: \(central.state.rawValue)")
        }
    }

    func centralManager(
        _ central: CBCentralManager,
        didDiscover peripheral: CBPeripheral,
        advertisementData: [String: Any],
        rssi RSSI: NSNumber
    ) {
        guard !seen.contains(peripheral.identifier) else {
            return
        }

        let advertisedName = advertisementData[CBAdvertisementDataLocalNameKey] as? String
        let name = peripheral.name ?? advertisedName ?? "(no name)"
        if !nameFilter.isEmpty && !name.lowercased().contains(nameFilter) {
            return
        }

        seen.insert(peripheral.identifier)
        append("\(peripheral.identifier.uuidString)\t\(name)\tRSSI \(RSSI)")
    }

    private func append(_ line: String) {
        lines.append(line)
        print(line)
    }

    private func finish(exitCode: Int32) {
        central.stopScan()
        let output = lines.joined(separator: "\n") + "\n"
        try? output.write(toFile: logPath, atomically: true, encoding: .utf8)
        exit(exitCode)
    }
}

func argumentValue(_ name: String, default defaultValue: String) -> String {
    let args = CommandLine.arguments
    guard let index = args.firstIndex(of: name), index + 1 < args.count else {
        return defaultValue
    }
    return args[index + 1]
}

let name = argumentValue("--name", default: "ELK-BLEDOB")
let timeout = TimeInterval(argumentValue("--timeout", default: "8")) ?? 8
let logPath = argumentValue("--log", default: "/tmp/codexled-ble-scan.log")

_ = Scanner(nameFilter: name, timeout: timeout, logPath: logPath)
RunLoop.main.run()
