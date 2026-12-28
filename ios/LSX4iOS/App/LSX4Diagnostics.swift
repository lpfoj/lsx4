// SPDX-License-Identifier: GPL-2.0-or-later
import Foundation

#if canImport(FirebaseCrashlytics)
@_silgen_name("LSXCrashBoot") func lsxCrashBoot()
@_silgen_name("LSXCrashSetPreference") func lsxCrashSetPreference(_ value:Int32)
@_silgen_name("LSXCrashTitle") func lsxCrashTitle(_ value:UnsafePointer<CChar>)
@_silgen_name("LSXCrashImportFailure") func lsxCrashImportFailure(_ code:Int32)

#else
func lsxCrashBoot() {}
func lsxCrashSetPreference(_ value:Int32) {}
func lsxCrashTitle(_ value:UnsafePointer<CChar>) {}
func lsxCrashImportFailure(_ code:Int32) {}
#endif

@objc(LSX4Diagnostics) final class LSX4Diagnostics:NSObject {
    static let shared=LSX4Diagnostics()
    @objc static func boot() { lsxCrashBoot() }
    func record(_ stage:String,_ details:[String:Any]=[:]) {
        guard stage == "import_failed", let code = details["code"] as? Int, let safe = Int32(exactly: code) else { return }
        DispatchQueue.main.async { lsxCrashImportFailure(safe) }
    }
    @discardableResult func startOperation(_ kind:String)->String {UUID().uuidString}
    func endOperation() {}
    func beforePicker(folder:Bool,completion:@escaping(Bool)->Void) {DispatchQueue.main.async {completion(true)}}
    func checkpoint(_ stage:String,details:[String:Any]=[:],completion:@escaping(Bool)->Void) {DispatchQueue.main.async {completion(true)}}
}
