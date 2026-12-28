// SPDX-License-Identifier: GPL-2.0-or-later
import SwiftUI

struct GoldSharingSettings:View {
    @State private var shareCrashes = UserDefaults.standard.bool(forKey:"lsx4.ios.crashReports.v1")
    @AppStorage(LSX4ReportSharing.key) private var enabled=true
    var body:some View {
        Form {
            Section {
                Toggle(P("sharing_toggle","Send Playable / Unplayable reports"),isOn:$enabled).accessibilityIdentifier("report-sharing-toggle")
                Text(P("sharing_instructions","Choose Library view → List. Hold a game for 4 seconds and release for Unplayable, or hold for 5 seconds for Playable. You can also use the game menu. The first public report asks for confirmation.")).accessibilityIdentifier("report-sharing-instructions")
            }
            Section {
                Text(P("sharing_scope","Playable appears in the app and on lsx45.app; Unplayable appears only on the website. Reports include the game, result, device model and specifications, iOS/app version and JIT mode. Optional screenshots and videos are public only when you select them."))
                Text(P("sharing_off_explanation","When sending is off, marks stay on this iPhone and report or attachment changes are not sent. You can still read the shared list. Existing public reports remain available."))
                Toggle(P("crash_share_label","Send crash reports"), isOn:Binding(get:{shareCrashes},set:{shareCrashes=$0;lsxCrashSetPreference($0 ? 1 : 0)})).accessibilityIdentifier("crash-sharing-toggle")
                Text(P("crash_share_scope","Optional. Firebase Crashlytics receives technical crash data, the game ID and memory warnings. Game files, saves and pairing files are not sent."))
            }.font(.footnote)
        }.accessibilityIdentifier("report-sharing-form").navigationTitle(P("sharing_title","Send data to server"))
            .onChange(of:enabled) {_,value in if !value {LSX4CommunityAPI.shared.cancelSubmissions()}}
    }
}

struct GoldLanguagePicker:View {
    @Binding var language:String
    var body:some View {
        List {
            ForEach(ConsoleLocalization.languages) {choice in
                Button {language=choice.id} label: {
                    HStack(spacing:12) {
                        Text(choice.flag).font(.title2)
                        Text(choice.label).foregroundStyle(.primary)
                        Spacer()
                        if language == choice.id {Image(systemName:"checkmark").foregroundStyle(.tint)}
                    }.contentShape(Rectangle()).padding(.vertical,4)
                }.accessibilityIdentifier("language-choice-"+choice.id)
                    .accessibilityAddTraits(language == choice.id ? .isSelected : [])
            }
        }.accessibilityIdentifier("language-options").navigationTitle(G("language","Language"))
    }
}
