// SPDX-License-Identifier: GPL-2.0-or-later
// Adapted from Leviidev/Husk built-in JIT helper; original license retained.
import Foundation




struct LSX4JITRequest: Codable, Sendable {
    static let itemKey = "lsx4-jit-request"

    enum Operation: String, Codable, Sendable {

        case prepare

        case enable
        case resetDDI
    }

    let operation: Operation
    let targetPID: Int32?
    let pairingData: Data?
    let scriptBase64: String?

    static func prepare(pairingData: Data) -> LSX4JITRequest {
        LSX4JITRequest(operation: .prepare, targetPID: nil,
                       pairingData: pairingData, scriptBase64: nil)
    }

    static func enable(targetPID: Int32, pairingData: Data,
                       scriptBase64: String) -> LSX4JITRequest {
        LSX4JITRequest(operation: .enable, targetPID: targetPID,
                       pairingData: pairingData, scriptBase64: scriptBase64)
    }

    static var resetDDI: LSX4JITRequest {
        LSX4JITRequest(operation: .resetDDI, targetPID: nil,
                       pairingData: nil, scriptBase64: nil)
    }

    struct Response: Codable, Sendable {
        static let itemKey = "lsx4-jit-response"
        let success: Bool
        let message: String
        let txmPresent: Bool?
    }
}
