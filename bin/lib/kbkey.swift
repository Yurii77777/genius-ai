// The owner's key for the knowledge base. The private key lives in the Secure Enclave of this Mac and
// signs only after Touch ID (or the Mac's password): no script, hook or agent can sign instead of the owner.
//   kbkey init <key.data> <pub.pem>      make the key (refuses to replace one)
//   kbkey sign <key.data> <reason>       stdin: bytes to sign → stdout: base64 DER signature, after Touch ID
import CryptoKit
import Foundation
import LocalAuthentication

func fail(_ m: String) -> Never { FileHandle.standardError.write((m + "\n").data(using: .utf8)!); exit(1) }
let a = CommandLine.arguments
guard a.count == 4 else { fail("usage: kbkey init <key.data> <pub.pem> | sign <key.data> <reason>") }
do {
    switch a[1] {
    case "init":
        if FileManager.default.fileExists(atPath: a[2]) || FileManager.default.fileExists(atPath: a[3]) { fail("the key exists") }
        var e: Unmanaged<CFError>?
        guard let ac = SecAccessControlCreateWithFlags(nil, kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
                                                       [.privateKeyUsage, .userPresence], &e) else { fail("access control") }
        let k = try SecureEnclave.P256.Signing.PrivateKey(accessControl: ac)
        try k.dataRepresentation.write(to: URL(fileURLWithPath: a[2]), options: .withoutOverwriting)
        try (k.publicKey.pemRepresentation + "\n").data(using: .utf8)!.write(to: URL(fileURLWithPath: a[3]), options: .withoutOverwriting)
    case "sign":
        let ctx = LAContext()
        ctx.localizedReason = String(a[3].prefix(400))
        if ProcessInfo.processInfo.environment["KBKEY_NO_UI"] != nil { ctx.interactionNotAllowed = true }
        let k = try SecureEnclave.P256.Signing.PrivateKey(dataRepresentation: Data(contentsOf: URL(fileURLWithPath: a[2])),
                                                          authenticationContext: ctx)
        let sig = try k.signature(for: FileHandle.standardInput.readDataToEndOfFile())
        print(sig.derRepresentation.base64EncodedString())
    default: fail("init or sign")
    }
} catch { fail("\(error.localizedDescription)") }
