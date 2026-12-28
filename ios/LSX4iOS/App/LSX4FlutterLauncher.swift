// SPDX-License-Identifier: GPL-2.0-or-later
import Combine
import Flutter
import SwiftUI
import UIKit




@MainActor final class LSX4FlutterLauncher: NSObject, FlutterStreamHandler {
    static let enabledKey = "lsx4.flutterLauncher.v1"

    static var enabled: Bool {
        UserDefaults.standard.object(forKey: enabledKey) as? Bool
            ?? Bundle.main.object(forInfoDictionaryKey: "LSX4FlutterLauncherDefault") as? Bool ?? false
    }
    static let shared = LSX4FlutterLauncher()


    private static let preferenceKeys = [
        "ui.layout": "gold.layout", "ui.theme": "gold.theme", "ui.sort": "gold.sort",
        "ui.reverse": "gold.reverse", "ui.manualOrder": "gold.manualOrder",
        "ui.music": "gold.music", "ui.effects": "gold.effects", "ui.language": "ui_language",
        "ui.showExecutionMode": "lsx4.showExecutionMode", "ui.updateDismissed": "lsx4.update.dismissed.v1",
    ]

    private let engine = FlutterEngine(name: "lsx4-launcher")
    private let model = ConsoleLibraryModel()
    private var sink: FlutterEventSink?
    private var observers: Set<AnyCancellable> = []
    private var refreshTimer: Timer?
    private var libraryVisible = false
    private weak var controller: FlutterViewController?
    private var lastGameIDs: [String] = []

    func makeController() -> UIViewController {
        LSX4Diagnostics.boot()
        engine.run()
        let messenger = engine.binaryMessenger
        FlutterMethodChannel(name: "app.lsx4/host", binaryMessenger: messenger).setMethodCallHandler { [weak self] call, result in
            MainActor.assumeIsolated { self?.handle(call, result: result) }
        }
        FlutterEventChannel(name: "app.lsx4/host/events", binaryMessenger: messenger).setStreamHandler(self)
        let controller = LSX4FlutterViewController(engine: engine, nibName: nil, bundle: nil)
        controller.onAppear = { [weak self] in self?.appeared() }
        controller.onDisappear = { [weak self] in self?.disappeared() }
        self.controller = controller
        observeModel()
        return controller
    }



    private func appeared() {
        libraryVisible = true
        UIApplication.shared.isIdleTimerDisabled = true
        model.refresh()
        model.publishInventory()
        GoldMenuAudio.shared.update(visible: UIApplication.shared.applicationState == .active)
#if LSX4_DEVICE_LOCAL_JIT
        LSX4JITInstallation.recordStatus()
        if LSX4JITInstallation.standalone, (try? LSX4PairingStore.read()) == nil { model.showingJITSetup = true }
#endif
        scheduleRefresh()
    }

    private func disappeared() {
        libraryVisible = false
        suspendLibrary()
    }

    private func suspendLibrary() {
        refreshTimer?.invalidate()
        refreshTimer = nil
        GoldMenuAudio.shared.stop()
    }

    private func resumeLibrary() {
        guard libraryVisible, UIApplication.shared.applicationState == .active else { return }
        GoldMenuAudio.shared.update(visible: true)
        if controller?.presentedViewController == nil { model.refresh() }
        scheduleRefresh()
    }

    private func scheduleRefresh() {
        refreshTimer?.invalidate()
        refreshTimer = nil
        guard libraryVisible, UIApplication.shared.applicationState == .active else { return }
        refreshTimer = Timer.scheduledTimer(withTimeInterval: model.pending == nil ? 10 : 2, repeats: false) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self, self.libraryVisible else { return }
                if UIApplication.shared.applicationState == .active, self.controller?.presentedViewController == nil {
                    self.model.refresh()
                }
                self.scheduleRefresh()
            }
        }
    }

    private func observeModel() {
        NotificationCenter.default.publisher(for: UIApplication.willResignActiveNotification)
            .receive(on: RunLoop.main).sink { [weak self] _ in self?.suspendLibrary() }
            .store(in: &observers)
        NotificationCenter.default.publisher(for: UIApplication.didBecomeActiveNotification)
            .receive(on: RunLoop.main).sink { [weak self] _ in self?.resumeLibrary() }
            .store(in: &observers)
        model.$games.receive(on: RunLoop.main).sink { [weak self] games in
            guard let self else { return }
            let ids = games.map(\.id)
            if ids != self.lastGameIDs { self.lastGameIDs = ids; self.emit(["type": "libraryChanged"]) }
        }.store(in: &observers)
        model.$status.combineLatest(model.$pending).receive(on: RunLoop.main).sink { [weak self] status, pending in
            guard let self else { return }
            if let pending { self.emit(["type": "launchProgress", "gameId": pending, "status": status]) }
            else { self.emit(["type": "launchEnded", "gameId": ""]) }
        }.store(in: &observers)
        model.$notice.compactMap { $0 }.receive(on: RunLoop.main).sink { [weak self] notice in
            self?.showNotice(notice)
        }.store(in: &observers)
#if LSX4_DEVICE_LOCAL_JIT
        model.$showingJITSetup.filter { $0 }.receive(on: RunLoop.main).sink { [weak self] _ in
            self?.present(LSX4JITSetupView()) { self?.model.showingJITSetup = false }
        }.store(in: &observers)
#endif
    }

    nonisolated func onListen(withArguments arguments: Any?, eventSink events: @escaping FlutterEventSink) -> FlutterError? {
        MainActor.assumeIsolated { sink = events }
        return nil
    }

    nonisolated func onCancel(withArguments arguments: Any?) -> FlutterError? {
        MainActor.assumeIsolated { sink = nil }
        return nil
    }

    private func emit(_ event: [String: Any]) { sink?(event) }



    private func handle(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
        let arguments = call.arguments as? [String: Any] ?? [:]
        switch call.method {
        case "info": result(info())
        case "games": result(games())
        case "launch":
            if let game = game(arguments["id"] as? String) { model.launch(game) }
            result(nil)
        case "artwork": artwork(arguments["id"] as? String, hero: arguments["hero"] as? Bool ?? false, result: result)
        case "platformGlyph": result(Self.appleGlyph())
        case "preferences": result(preferences(call.arguments as? [String] ?? []))
        case "setPreference":
            setPreference(arguments["key"] as? String, arguments["value"])
            result(nil)
        case "secureSession":
            let session = LSX4AccountCredentials.value
            result(session.isEmpty ? nil : session)
        case "setSecureSession":
            if let session = call.arguments as? [String: String], let token = session["token"], let id = session["id"] {
                do { try LSX4AccountCredentials.save(token: token, id: id); result(nil) }
                catch { result(FlutterError(code: "secure-storage", message: error.localizedDescription, details: nil)) }
            } else {
                LSX4AccountCredentials.clear()
                result(nil)
            }
        case "openNative":
            if openRoute(arguments["route"] as? String ?? "") { result(nil) }
            else { result(FlutterError(code: "unsupported", message: "route", details: arguments["route"])) }
        case "settings":
            result(settings(scope: arguments["scope"] as? String ?? "global", keys: arguments["keys"] as? [String] ?? []))
        case "setSettings":
            setSettings(scope: arguments["scope"] as? String ?? "global", values: arguments["values"] as? [String: Any] ?? [:])
            result(nil)
        case "patchState": result(patchState(arguments["game"] as? String))
        case "setPatchState":
            setPatchState(arguments)
            result(nil)
        case "reportContext":
            var context: [String: Any] = ["device": "Apple " + GoldReportDevice.model,
                                          "osVersion": UIDevice.current.systemVersion,
                                          "executionMode": ConsoleExecutionMode.selected.label,
                                          "sharing": LSX4ReportSharing.enabled]
            if let data = try? JSONEncoder().encode(GoldReportDevice.hardware),
               let hardware = try? JSONSerialization.jsonObject(with: data) as? [String: Any] { context["hardware"] = hardware }
            result(context)
        case "hiddenGames":
            result(LSX4GameRemoval.hiddenIDs().sorted().map { id -> [String: Any] in
                ["id": id, "title": game(id)?.title ?? id, "installed": game(id)?.folder != nil]
            })
        case "restoreGame":
            if let id = arguments["id"] as? String {
                LSX4GameRemoval.restoreToList(id)
                emit(["type": "libraryChanged"])
            }
            result(nil)
        case "setGameStatus":
            if let id = game(arguments["id"] as? String)?.id {
                switch arguments["status"] as? String {
                case "playable": UserDefaults.standard.set("supported", forKey: "gold.status." + id)
                case "unplayable": UserDefaults.standard.set("unsupported", forKey: "gold.status." + id)
                default: UserDefaults.standard.removeObject(forKey: "gold.status." + id)
                }
                emit(["type": "libraryChanged"])
            }
            result(nil)
        case "markGame":
            if let game = game(arguments["id"] as? String) { mark(game, playable: arguments["playable"] as? Bool ?? false) }
            result(nil)
        case "openUrl":
            if let url = URL(string: arguments["url"] as? String ?? ""), url.scheme == "https", url.host?.isEmpty == false, url.user == nil {
                UIApplication.shared.open(url)
                result(nil)
            } else {
                result(FlutterError(code: "unsupported", message: "url", details: nil))
            }
        default: result(FlutterMethodNotImplemented)
        }
    }



    private static func settingsKey(scope: String, key: String) -> String? {
        if key.hasPrefix("managed_") {
            let part = scope.hasPrefix("game:") ? "game." + scope.dropFirst(5) : "global"
            return "lsx4.managed.v1.\(part).\(key)"
        }
        return scope == "global" ? key : nil
    }

    private func settings(scope: String, keys: [String]) -> [String: Any] {
        var values: [String: Any] = [:]
        for key in keys {
            if let stored = Self.settingsKey(scope: scope, key: key), let value = UserDefaults.standard.object(forKey: stored) {
                values[key] = value
            }
        }
        return values
    }

    private func setSettings(scope: String, values: [String: Any]) {
        for (key, value) in values {
            guard let stored = Self.settingsKey(scope: scope, key: key) else { continue }
            if value is NSNull { UserDefaults.standard.removeObject(forKey: stored) } else { UserDefaults.standard.set(value, forKey: stored) }
        }
    }



    private func mark(_ game: ConsoleTitle, playable: Bool) {
        if LSX4ReportSharing.enabled {
            present(GoldQuickMarkView(game: game, result: playable ? .playable : .unplayable))
        } else {
            UserDefaults.standard.set(playable ? "supported" : "unsupported", forKey: "gold.status." + game.id)
            emit(["type": "libraryChanged"])
            showNotice(P("sharing_off_message", "Sending is off. Marks are saved on this iPhone. Enable report sharing in Settings to publish."))
        }
    }

    private func patchState(_ id: String?) -> [String: Any] {
        let store = IOSGamePatchStore()
        guard let game = store.games.first(where: { $0.id == id }) else {
            return ["enabled": false, "canDisable": true, "source": "android", "checked": [String: Bool]()]
        }
        var checked: [String: Bool] = [:]
        for patch in store.patches(game) { checked[patch.id] = store.checked(patch, game: game) }
        return ["enabled": store.enabled(game), "canDisable": true, "source": store.source(game), "checked": checked]
    }

    private func setPatchState(_ arguments: [String: Any]) {
        let store = IOSGamePatchStore()
        guard let game = store.games.first(where: { $0.id == arguments["game"] as? String }) else { return }
        if let source = arguments["source"] as? String { store.setSource(source, game: game) }
        if let enabled = arguments["enabled"] as? Bool { store.setEnabled(enabled, game: game) }
        if arguments["reset"] as? Bool == true { store.reset(game) }
        if let checked = arguments["checked"] as? [String: Bool] {
            for patch in store.patches(game) {
                if let value = checked[patch.id] { store.setChecked(value, patch: patch, game: game) }
            }
        }
    }

    private func info() -> [String: Any] {
        var capabilities = ["executionModes", "updateCheck", "import.folder", "import.pkg", "import.local",
                            "settings.sharing", "settings.hiddenGames", "game.ps5Settings",
                            "markGame.nativeReport", "sharing.reports"]
#if canImport(FirebaseCrashlytics)
        capabilities.append(contentsOf: ["crashReporting", "crashReportingOptIn"])
#endif
#if LSX4_DEVICE_LOCAL_JIT
        capabilities.append("jitSetup")
#endif
        var info: [String: Any] = ["appVersion": LSX4UpdatePolicy.currentVersion,
                "locale": Self.uiLanguage(LSX4AppText.language), "capabilities": capabilities]
        if let built = LSX4UpdatePolicy.buildDate { info["buildDate"] = ISO8601DateFormatter().string(from: built) }
        return info
    }

    private func games() -> [[String: Any]] {
        let hidden = LSX4GameRemoval.hiddenIDs()
        return model.games.filter { !hidden.contains($0.id) }.map { game in
            var entry: [String: Any] = ["id": game.id, "title": game.title, "sizeBytes": game.bytes,
                                        "installed": game.folder != nil]
            if let fps = GoldObservation.byID[game.id]?.fps { entry["observedFps"] = fps }
            switch UserDefaults.standard.string(forKey: "gold.status." + game.id) {
            case "supported": entry["status"] = "playable"
            case "unsupported": entry["status"] = "unplayable"
            default: entry["status"] = "unknown"
            }
            return entry
        }
    }

    private func game(_ id: String?) -> ConsoleTitle? { model.games.first { $0.id == id } }

    private func artwork(_ id: String?, hero: Bool, result: @escaping FlutterResult) {
        guard let game = game(id), let url = GoldArtwork.url(game, hero: hero) else { result(nil); return }
        Task.detached(priority: .utility) {
            let data = GoldArtwork.load(url, large: hero)?.pngData()
            await MainActor.run { result(data.map(FlutterStandardTypedData.init(bytes:))) }
        }
    }


    private static func appleGlyph() -> FlutterStandardTypedData? {
        let configuration = UIImage.SymbolConfiguration(pointSize: 96, weight: .regular)
        guard let symbol = UIImage(systemName: "apple.logo", withConfiguration: configuration)?
            .withTintColor(.white, renderingMode: .alwaysOriginal) else { return nil }
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let image = UIGraphicsImageRenderer(size: symbol.size, format: format).image { _ in
            symbol.draw(in: CGRect(origin: .zero, size: symbol.size))
        }
        return image.pngData().map(FlutterStandardTypedData.init(bytes:))
    }

    private static func uiLanguage(_ stored: String) -> String { stored == "zh-Hans" || stored == "zh-CN" ? "zh" : stored }


    private static func storedKey(_ key: String) -> String {
        if key.hasPrefix("ui.notes.") { return "gold.notes." + key.dropFirst("ui.notes.".count) }

        if key == "community.receipts" { return LSX4ReportOwnership.receiptKey }
        if key == "community.reportGames" { return LSX4ReportOwnership.mappingKey }
        if key == "community.sharing" { return LSX4ReportSharing.key }
        if key == "diagnostics.crashReports" { return "lsx4.ios.crashReports.v1" }
        return preferenceKeys[key] ?? key
    }

    private func preferences(_ keys: [String]) -> [String: Any] {
        var values: [String: Any] = [:]
        for key in keys {
            if key == "diagnostics.crashReports" {
                values[key] = UserDefaults.standard.bool(forKey: Self.storedKey(key))
                continue
            }
            guard let value = UserDefaults.standard.object(forKey: Self.storedKey(key)) else { continue }
            values[key] = key == "ui.language" ? Self.uiLanguage(value as? String ?? "en") : value
        }
        return values
    }

    private func setPreference(_ key: String?, _ value: Any?) {
        guard let key else { return }
        if key == "diagnostics.crashReports" {
            guard let enabled = value as? Bool else { return }
            lsxCrashSetPreference(enabled ? 1 : 0)
            return
        }
        let stored = Self.storedKey(key)
        if value == nil || value is NSNull { UserDefaults.standard.removeObject(forKey: stored); return }
        if key == "ui.language", let tag = value as? String {
            UserDefaults.standard.set(tag == "zh" ? "zh-Hans" : tag, forKey: stored)
            return
        }
        UserDefaults.standard.set(value, forKey: stored)

        if key == "community.sharing", value as? Bool == false { LSX4CommunityAPI.shared.cancelSubmissions() }
    }



    private func openRoute(_ route: String) -> Bool {
        if route.hasPrefix("game:"), let game = game(String(route.dropFirst(5))) {
            present(GoldGameDetails(game: game, removalAllowed: model.pending == nil))
            return true
        }
        if route.hasPrefix("remove:"), let game = game(String(route.dropFirst(7))) {
            present(LSX4GameRemovalSheet(game: game, allowed: model.pending == nil))
            return true
        }
        if route.hasPrefix("gameSettings:"), let game = game(String(route.dropFirst(13))), game.id.hasPrefix("PPSA") {
            present(GoldPage(title: game.title) { GoldPS5GameSettings(title: game.id) })
            return true
        }
        if route.hasPrefix("report:"), let game = game(String(route.dropFirst(7))) {
            present(GoldPublicReportView(game: game))
            return true
        }
        switch route {
        case "settings": present(GoldSettingsView(audio: GoldMenuAudio.shared))
        case "settings:graphics": present(GoldPage(title: G("category_graphics", "Graphics")) { GoldGraphicsSettingsView() })
        case "settings:cpu": present(GoldPage(title: G("category_cpu_tuning", "CPU tuning")) { GoldCpuSettingsView() })
        case "settings:controls": present(GoldPage(title: G("category_controls", "Controls")) { GoldControlsView() })
        case "settings:sharing": present(GoldPage(title: P("sharing_title", "Send data to server")) { GoldSharingSettings() })
        case "settings:hidden": present(GoldPage(title: P("game_hidden_title", "Hidden games")) { GoldHiddenGamesView() })
        case "settings:ps5": present(GoldPage(title: G("ps5_preset_title", "PS5 Settings")) { PS5SettingsView() })
#if LSX4_DEVICE_LOCAL_JIT
        case "jitSetup": present(LSX4JITSetupView())
#endif
        case "themes": present(GoldThemesView())
        case "device": present(GoldDeviceView())
        case "cache": present(GoldCacheView(games: model.games))
        case "users": present(GoldPage(title: P("members_title", "All users")) { GoldMemberDirectory() })
        case "compatibility": present(GoldCompatibilityView(games: model.games))
        case "import:folder", "import:pkg", "import:local": present(LSX4PkgImportView())
        default: return false
        }
        return true
    }

    private func present<Content: View>(_ content: Content, onDismiss: (() -> Void)? = nil) {
        guard let controller, controller.presentedViewController == nil else { return }
        let theme = GoldTheme(rawValue: UserDefaults.standard.integer(forKey: "gold.theme")) ?? .azure
        let pad = controller.traitCollection.userInterfaceIdiom == .pad
        let sheet = LSX4NativeSheetController(rootView: AnyView(content
            .tint(theme.accent).foregroundStyle(.white).preferredColorScheme(.dark)
            .environment(\.goldPadPresentation, pad)
            .environment(\.locale, Locale(identifier: LSX4AppText.language))))
        sheet.modalPresentationStyle = pad ? .formSheet : .pageSheet
        sheet.onDismiss = { [weak self] in
            onDismiss?()
            guard let self else { return }

            self.model.refresh()
            self.model.publishInventory()
            self.emit(["type": "libraryChanged"])
        }
        controller.present(sheet, animated: true)
    }

    private func showNotice(_ text: String) {
        guard let controller, controller.presentedViewController == nil else { return }
        let alert = UIAlertController(title: "LSX4", message: text, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "OK", style: .default) { [weak self] _ in self?.model.notice = nil })
        controller.present(alert, animated: true)
    }
}


final class LSX4FlutterViewController: FlutterViewController {
    var onAppear: (() -> Void)?
    var onDisappear: (() -> Void)?
    override var prefersStatusBarHidden: Bool { traitCollection.userInterfaceIdiom == .phone }
    override var supportedInterfaceOrientations: UIInterfaceOrientationMask {
        traitCollection.userInterfaceIdiom == .pad ? .all : .allButUpsideDown
    }
    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        onAppear?()
    }
    override func viewWillDisappear(_ animated: Bool) {
        super.viewWillDisappear(animated)
        onDisappear?()
    }
}


final class LSX4NativeSheetController: UIHostingController<AnyView> {
    var onDismiss: (() -> Void)?
    override func viewDidDisappear(_ animated: Bool) {
        super.viewDidDisappear(animated)
        if isBeingDismissed || presentingViewController == nil { onDismiss?(); onDismiss = nil }
    }
}


struct LSX4GameRemovalSheet: View {
    let game: ConsoleTitle
    let allowed: Bool
    @State private var busy = false
    var body: some View {
        GoldPage(title: game.title, dismissDisabled: busy) {
            Form { GoldGameRemovalSection(game: game, allowed: allowed, busy: $busy) }
                .scrollContentBackground(.hidden).disabled(busy)
        }
    }
}
