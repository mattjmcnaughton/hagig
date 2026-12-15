import SwiftUI

/// Open at login, as explicit effects. The shell supplies `SMAppService.mainApp`;
/// the render harness and tests supply `inert`, which changes nothing.
public struct LoginItem {
    public enum Status: Equatable { case enabled, disabled, requiresApproval }
    public let status: () -> Status
    /// Register (true) or unregister (false); false when that failed.
    public let set: (Bool) -> Bool
    /// System Settings › Login Items, for approval.
    public let openSettings: () -> Void

    public init(status: @escaping () -> Status, set: @escaping (Bool) -> Bool,
                openSettings: @escaping () -> Void) {
        self.status = status; self.set = set; self.openSettings = openSettings
    }

    public static var inert: LoginItem {
        LoginItem(status: { .disabled }, set: { _ in false }, openSettings: {})
    }
}

/// Every setting in the settings file, edited in the popover and written by
/// the backend (`hagig settings set`), which validates them as the server
/// will. Stock controls and system colours only, like `HagigView`.
@MainActor
struct SettingsView: View {
    @ObservedObject var preferences: Preferences
    /// Nil hides Open at login.
    let loginItem: LoginItem?
    /// Shows the logs folder in Finder; nil hides the button.
    let revealLogs: ((String) -> Void)?
    @State private var draft: Draft
    @State private var loginStatus = LoginItem.Status.disabled
    @State private var loginFailed = false
    /// A key being typed; cleared once handed to the helper. Never stored here.
    @State private var newKey = ""
    @State private var enteringKey = false

    /// Vocabulary is edited as one term per line.
    struct Draft: Equatable {
        var modelID: String
        var editorMode: String
        var isolated: Bool
        var vocabulary: String
        var recordShortcut: String
        var cancelShortcut: String
        var copyShortcut: String
        var dismissShortcut: String
        var external: Bool
        var provider: String
        var baseURL: String
        var externalModel: String
        var sendVocabulary: Bool
        /// Other… chosen in the model menu, before a name is typed.
        var otherModel = false

        /// The model menu's tag for a model name typed by hand.
        static let other = "\u{1}other"

        init(_ stored: StoredSettings?, fallbackModel: String?) {
            modelID = stored?.modelId ?? fallbackModel ?? ""
            editorMode = stored?.editorMode ?? "standard"
            isolated = stored?.networkIsolation != "disabled"
            vocabulary = (stored?.vocabulary ?? []).joined(separator: "\n")
            recordShortcut = stored?.recordShortcut ?? Shortcut.defaultRecord
            cancelShortcut = stored?.cancelShortcut ?? Shortcut.defaultCancel
            copyShortcut = stored?.copyShortcut ?? Shortcut.defaultCopy
            dismissShortcut = stored?.dismissShortcut ?? Shortcut.defaultDismiss
            external = stored?.external ?? false
            provider = stored?.provider ?? "openai"
            baseURL = stored?.baseUrl ?? ""
            externalModel = stored?.externalModel ?? ""
            sendVocabulary = stored?.sendVocabulary ?? false
        }

        var stored: StoredSettings {
            let terms = vocabulary.split(whereSeparator: \.isNewline)
                .map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
            let model = externalModel.trimmingCharacters(in: .whitespaces)
            let url = baseURL.trimmingCharacters(in: .whitespaces)
            return StoredSettings(modelId: modelID.isEmpty ? nil : modelID, editorMode: editorMode,
                                  networkIsolation: isolated ? "required" : "disabled", vocabulary: terms,
                                  recordShortcut: recordShortcut, cancelShortcut: cancelShortcut,
                                  copyShortcut: copyShortcut, dismissShortcut: dismissShortcut,
                                  transcriptionMode: external ? "external" : "local", provider: provider,
                                  // A preset's address is fixed; the backend refuses one.
                                  baseUrl: provider == "custom" && !url.isEmpty ? url : nil,
                                  externalModel: model.isEmpty ? nil : model, sendVocabulary: sendVocabulary)
        }

        /// Local needs a model; Custom, and Other…, need a model name, and
        /// Custom an address too. The backend validates the values themselves.
        var transcriptionReady: Bool {
            guard external else { return !modelID.isEmpty }
            let named = !externalModel.trimmingCharacters(in: .whitespaces).isEmpty
            guard provider == "custom" else { return !otherModel || named }
            return !baseURL.trimmingCharacters(in: .whitespaces).isEmpty && named
        }

        /// A new provider starts from its default model: a model name from
        /// one provider means nothing, or something else, at another.
        mutating func choose(provider: String) {
            guard provider != self.provider else { return }
            self.provider = provider
            externalModel = ""
            otherModel = false
        }

        /// The model menu's selection: a suggested model's ID, or `other` for
        /// a name that is not one of them (so existing files keep theirs).
        func modelChoice(_ preset: ProviderPreset) -> String {
            let model = externalModel.trimmingCharacters(in: .whitespaces)
            if otherModel || !(model.isEmpty || preset.models.contains { $0.id == model }) { return Self.other }
            return model.isEmpty ? preset.model : model
        }

        /// Choosing the default clears the name, so the file follows the preset.
        mutating func choose(model: String, preset: ProviderPreset) {
            otherModel = model == Self.other
            if !otherModel { externalModel = model == preset.model ? "" : model }
        }

        /// The chosen suggestion, if one is chosen; nil for Other… and Custom.
        func suggestion(_ preset: ProviderPreset?) -> PresetModel? {
            guard provider != "custom", let preset else { return nil }
            let choice = modelChoice(preset)
            return preset.models.first { $0.id == choice }
        }

        /// All four parse and differ pairwise, as the backend requires.
        var shortcutsValid: Bool {
            let parsed = [recordShortcut, cancelShortcut, copyShortcut, dismissShortcut].compactMap(Shortcut.init)
            return parsed.count == 4 && Set(parsed).count == 4
        }

        /// Every value parses, but two are the same chord.
        var shortcutsConflict: Bool {
            let parsed = [recordShortcut, cancelShortcut, copyShortcut, dismissShortcut].compactMap(Shortcut.init)
            return parsed.count == 4 && Set(parsed).count < 4
        }
    }

    init(preferences: Preferences, loginItem: LoginItem? = nil, revealLogs: ((String) -> Void)? = nil) {
        self.preferences = preferences
        self.loginItem = loginItem
        self.revealLogs = revealLogs
        _draft = State(initialValue: Draft(preferences.settings, fallbackModel: Self.firstInstalled(preferences)))
    }

    private static func firstInstalled(_ preferences: Preferences) -> String? {
        preferences.models.first { $0.installed == "installed" }?.id
    }

    /// The file exists but does not load: saving replaces it, and says so.
    private var replacing: Bool { preferences.settingsExist && preferences.settings == nil }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Settings").font(.system(size: 21, weight: .semibold, design: .serif))
                .accessibilityAddTraits(.isHeader)
            transcription
            if !draft.external { model }
            field("Editor") {
                Picker("Editor", selection: $draft.editorMode) {
                    Text("Standard").tag("standard")
                    Text("Vim").tag("vim")
                }
                .pickerStyle(.segmented).labelsHidden()
            }
            field("Vocabulary, one term per line") {
                TextEditor(text: $draft.vocabulary)
                    .font(.system(size: 12))
                    .frame(height: 64)
                    .scrollContentBackground(.hidden)
                    .padding(4)
                    .background(HagigView.panel, in: RoundedRectangle(cornerRadius: 6, style: .continuous))
                    .accessibilityLabel("Vocabulary, one term per line")
                if let unused = vocabularyUnused {
                    Text(unused).font(.system(size: 11)).foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if !draft.external {
                VStack(alignment: .leading, spacing: 4) {
                    Toggle("Block the transcription worker's network", isOn: $draft.isolated)
                        .toggleStyle(.checkbox)
                    if !draft.isolated {
                        Text("The worker then runs without the macOS network sandbox. Hagig still never uploads or downloads while transcribing.")
                            .font(.system(size: 11)).foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            VStack(alignment: .leading, spacing: 14) {
                shortcuts
                if let loginItem { login(loginItem) }
            }
            if replacing {
                Text("The settings file could not be read. Saving replaces it with these settings.")
                    .font(.system(size: 11)).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
            }
            status
            if let path = preferences.settingsPath {
                Text(path).font(.system(size: 10, design: .monospaced)).foregroundStyle(.tertiary)
                    .lineLimit(2).truncationMode(.middle)
                    .accessibilityLabel("Settings file: \(path)")
            }
            if let logs = preferences.logsDir { logsRow(logs) }
            HStack(spacing: 8) {
                Button { preferences.close() } label: { Text("Done").frame(width: 92) }
                    .controlSize(.large).buttonStyle(.bordered).keyboardShortcut(.cancelAction)
                Button { preferences.save(draft.stored, replace: replacing) } label: {
                    Text(replacing ? "Replace and save" : "Save").frame(maxWidth: .infinity)
                }
                .controlSize(.large).buttonStyle(.borderedProminent)
                .keyboardShortcut("s", modifiers: .command)
                .disabled(!draft.transcriptionReady || !draft.shortcutsValid || preferences.saving || !preferences.hasHelper)
            }
        }
        .onAppear {
            // The system's own answer each time the page shows.
            if let loginItem { loginStatus = loginItem.status() }
        }
        .onChange(of: preferences.settingsRevision) { _ in
            draft = Draft(preferences.settings, fallbackModel: draft.modelID.isEmpty
                          ? Self.firstInstalled(preferences) : draft.modelID)
        }
    }

    /// Where speech is transcribed. On this Mac is the default; External API
    /// is the explicit opt-in that uploads each recording, labelled as such.
    private var transcription: some View {
        field("Transcription") {
            VStack(alignment: .leading, spacing: 8) {
                Picker("Transcription", selection: $draft.external) {
                    Text("On this Mac").tag(false)
                    Text("External API").tag(true)
                }
                .pickerStyle(.segmented).labelsHidden()
                if draft.external {
                    external
                } else if !preferences.hasLocalEngine {
                    Text("This build has no on-device engine. Choose External API, or install the full build.")
                        .font(.system(size: 11)).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
                } else {
                    Text("Audio and transcripts stay on this Mac.")
                        .font(.system(size: 11)).foregroundStyle(.secondary)
                }
            }
        }
    }

    private static let providers = [("openai", "OpenAI"), ("openrouter", "OpenRouter"), ("custom", "Custom")]

    @ViewBuilder private var external: some View {
        let preset = preferences.presets[draft.provider]
        let destination = draft.provider == "custom"
            ? (draft.baseURL.isEmpty ? "the address below" : draft.baseURL) : preset?.baseUrl ?? providerName(draft.provider)
        Label {
            Text("Each recording leaves this Mac: its audio\(draft.sendVocabulary ? " and vocabulary" : "") is uploaded to \(destination) for transcription. If that fails, Hagig reports it and never transcribes on this Mac instead.")
                .fixedSize(horizontal: false, vertical: true)
        } icon: { Image(systemName: "cloud") }
            .font(.system(size: 11)).foregroundStyle(.orange)
            .accessibilityLabel("External API: audio leaves this Mac")
        if preferences.engines != nil, !preferences.hasRemoteEngine {
            Text("This build does not include external transcription.")
                .font(.system(size: 11)).foregroundStyle(.orange)
        }
        Picker("Provider", selection: Binding(get: { draft.provider }, set: { draft.choose(provider: $0) })) {
            ForEach(Self.providers, id: \.0) { Text($0.1).tag($0.0) }
        }
        .onChange(of: draft.provider) { _ in enteringKey = false; newKey = "" }
        if draft.provider == "custom" {
            TextField("https://…/v1", text: $draft.baseURL)
                .textFieldStyle(.roundedBorder).font(.system(size: 12, design: .monospaced))
                .autocorrectionDisabled().accessibilityLabel("Base URL")
        }
        externalModel(draft.provider == "custom" ? nil : preset)
        Toggle("Also send vocabulary as a hint", isOn: $draft.sendVocabulary).toggleStyle(.checkbox)
        if let note = vocabularyNote(draft.suggestion(preset)) {
            Text(note.text).font(.system(size: 11)).foregroundStyle(note.warning ? Color.orange : Color.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        apiKey
    }

    /// A menu of the provider's suggested models plus Other…, which types any
    /// name; a plain name field for Custom or a helper without suggestions.
    @ViewBuilder private func externalModel(_ preset: ProviderPreset?) -> some View {
        if let preset, !preset.models.isEmpty {
            let choice = draft.modelChoice(preset)
            HStack(spacing: 8) {
                Text("Model").frame(width: 52, alignment: .leading)
                Picker("Model", selection: Binding(get: { choice },
                                                   set: { draft.choose(model: $0, preset: preset) })) {
                    ForEach(preset.models) { Text($0.name).tag($0.id) }
                    Divider()
                    Text("Other…").tag(Draft.other)
                }
                .labelsHidden().accessibilityLabel("External model")
            }
            Group {
                if choice == Draft.other {
                    TextField("Model ID, such as \(preset.model)", text: $draft.externalModel)
                        .textFieldStyle(.roundedBorder).font(.system(size: 12, design: .monospaced))
                        .autocorrectionDisabled().accessibilityLabel("Other model ID")
                } else {
                    let isDefault = choice == preset.model
                    // "· default" only where it fits on the ID's line.
                    ViewThatFits(in: .horizontal) {
                        Text(isDefault ? "\(choice) · default" : choice).lineLimit(1)
                        Text(choice)
                    }
                    .font(.system(size: 10, design: .monospaced)).foregroundStyle(.secondary)
                    .textSelection(.enabled)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel("Model ID: \(choice)\(isDefault ? ", the default" : "")")
                }
            }
            .padding(.leading, 60)
        } else {
            HStack(spacing: 8) {
                Text("Model").frame(width: 52, alignment: .leading)
                TextField(preset?.model ?? "Model name", text: $draft.externalModel)
                    .textFieldStyle(.roundedBorder).font(.system(size: 12, design: .monospaced))
                    .autocorrectionDisabled().accessibilityLabel("External model")
            }
        }
    }

    /// Whether the chosen model uses the vocabulary, from the backend's
    /// suggestions; a name typed by hand is not known. A warning only while
    /// the vocabulary is being sent.
    private func vocabularyNote(_ model: PresetModel?) -> (text: String, warning: Bool)? {
        let sending = draft.sendVocabulary
        let unknown = sending ? ("Hagig can't tell whether this model uses the vocabulary.", false) : nil
        guard let model else { return unknown }
        switch model.vocabulary {
        case "used":
            return ("\(model.name) uses the vocabulary as a hint.", false)
        case "ignored":
            return (sending ? "\(model.name) ignores the vocabulary: it is uploaded but not used."
                            : "\(model.name) does not use the vocabulary.", sending)
        case "some_providers":
            return ("\(model.name) uses the vocabulary only when \(providerName(draft.provider)) routes the recording to a provider that accepts it.", sending)
        default:
            return unknown
        }
    }

    /// Under the vocabulary: why External API will not use it, if it won't.
    private var vocabularyUnused: String? {
        guard draft.external else { return nil }
        guard draft.sendVocabulary else { return "Not sent to the External API while Also send vocabulary as a hint is off." }
        if let model = draft.suggestion(preferences.presets[draft.provider]), model.vocabulary == "ignored" {
            return "Not used: \(model.name) ignores the vocabulary."
        }
        return nil
    }

    /// Only whether a key is saved; Replace and Remove apply at once, through
    /// the helper, into the macOS Keychain.
    @ViewBuilder private var apiKey: some View {
        let provider = draft.provider
        let saved = preferences.apiKeys[provider] == true
        HStack(spacing: 8) {
            Text("API key").fixedSize()
            Label(saved ? "Saved" : "Not set", systemImage: saved ? "key.fill" : "key")
                .font(.system(size: 12, weight: .medium)).lineLimit(1).fixedSize()
                .foregroundStyle(saved ? Color.secondary : Color.orange)
                .accessibilityLabel(saved ? "API key saved in Keychain" : "API key not set")
            Spacer(minLength: 0)
            if !enteringKey {
                Button(saved ? "Replace…" : "Add…") { enteringKey = true }.controlSize(.small).fixedSize()
                if saved {
                    Button("Remove") { preferences.removeKey(provider: provider) }.controlSize(.small).fixedSize()
                }
            }
        }
        .disabled(preferences.changingKey || !preferences.hasHelper)
        if enteringKey {
            HStack(spacing: 8) {
                SecureField("Paste the \(providerName(provider)) API key", text: $newKey)
                    .textFieldStyle(.roundedBorder).accessibilityLabel("New API key")
                Button("Save key") {
                    preferences.setKey(newKey, provider: provider)
                    newKey = ""
                    enteringKey = false
                }
                .controlSize(.small).disabled(newKey.trimmingCharacters(in: .whitespaces).isEmpty)
                Button("Cancel") { newKey = ""; enteringKey = false }.controlSize(.small)
            }
        }
        if let failure = preferences.keyFailure {
            Text(Preferences.explain(failure)).font(.system(size: 11)).foregroundStyle(.orange)
        }
    }

    @ViewBuilder private var model: some View {
        let installed = preferences.models.filter { $0.installed == "installed" }
        field("Model") {
            if installed.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("No model is downloaded yet.").foregroundStyle(.secondary)
                    Button("Download a model…") { preferences.open(.models) }
                }
            } else {
                HStack {
                    Picker("Model", selection: $draft.modelID) {
                        ForEach(installed) { Text($0.name).tag($0.id) }
                        if !installed.contains(where: { $0.id == draft.modelID }) {
                            Text(draft.modelID.isEmpty ? "Choose…" : modelDisplayName(draft.modelID) + " (not downloaded)")
                                .tag(draft.modelID)
                        }
                    }
                    .labelsHidden()
                    Button("Models…") { preferences.open(.models) }.controlSize(.small)
                }
            }
        }
    }

    /// Typed in the config syntax, with the parsed chord beside each. Record and
    /// Cancel work from any app; Copy and Dismiss only in review.
    private var shortcuts: some View {
        field("Shortcuts") {
            VStack(alignment: .leading, spacing: 6) {
                shortcutRow("Record", placeholder: Shortcut.defaultRecord, text: $draft.recordShortcut)
                shortcutRow("Cancel", placeholder: Shortcut.defaultCancel, text: $draft.cancelShortcut)
                shortcutRow("Copy", placeholder: Shortcut.defaultCopy, text: $draft.copyShortcut,
                            accessibility: "Copy and close")
                shortcutRow("Dismiss", placeholder: Shortcut.defaultDismiss, text: $draft.dismissShortcut)
                if draft.shortcutsConflict {
                    Text("Each shortcut needs a different chord.")
                        .font(.system(size: 11)).foregroundStyle(.orange)
                }
                Text("Hold Record to talk, or tap it to start and again to stop. Copy and Dismiss work only while a transcript is in review; without cmd, the editor (Vim keys) may take them. Modifiers cmd, ctrl, option, shift; keys a–z, 0–9, f1–f12, space, return, tab, escape, by US key position.")
                    .font(.system(size: 10)).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let issue = preferences.shortcutIssue {
                    Text(issue).font(.system(size: 11)).foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private func shortcutRow(_ label: String, placeholder: String, text: Binding<String>,
                             accessibility: String? = nil) -> some View {
        let parsed = Shortcut(text.wrappedValue)
        let name = accessibility ?? label
        return HStack(spacing: 8) {
            Text(label).frame(width: 52, alignment: .leading)
            TextField(placeholder, text: text)
                .textFieldStyle(.roundedBorder)
                .font(.system(size: 12, design: .monospaced))
                .autocorrectionDisabled()
                .accessibilityLabel("\(name) shortcut")
            Text(parsed?.display ?? "Not valid")
                .font(.system(size: 12, weight: parsed == nil ? .regular : .medium))
                .foregroundStyle(parsed == nil ? Color.orange : Color.secondary)
                .frame(width: 64, alignment: .leading)
                .accessibilityLabel(parsed.map { "\(name) shortcut is \($0.display)" } ?? "\(name) shortcut is not valid")
        }
    }

    /// Where `app.log` and `server.log` are; content-free (TDD §10).
    private func logsRow(_ path: String) -> some View {
        HStack(spacing: 8) {
            Text("Logs").font(.system(size: 11, weight: .medium)).foregroundStyle(.secondary)
            Text(path).font(.system(size: 10, design: .monospaced)).foregroundStyle(.tertiary)
                .lineLimit(1).truncationMode(.middle)
                .accessibilityLabel("Logs folder: \(path)")
            Spacer(minLength: 0)
            if let revealLogs {
                Button("Show in Finder") { revealLogs(path) }.controlSize(.small)
            }
        }
    }

    /// Applies at once, outside the Save draft.
    private func login(_ item: LoginItem) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Toggle("Open at login", isOn: Binding(
                get: { loginStatus != .disabled },
                set: { on in
                    loginFailed = !item.set(on)
                    loginStatus = item.status()
                }))
                .toggleStyle(.checkbox)
            if loginStatus == .requiresApproval {
                HStack(spacing: 8) {
                    Text("Allow Hagig in Login Items to finish.").font(.system(size: 11)).foregroundStyle(.secondary)
                    Button("Open Login Items") { item.openSettings() }.controlSize(.small)
                }
            }
            if loginFailed {
                Text("Open at login could not be changed.").font(.system(size: 11)).foregroundStyle(.orange)
            }
        }
    }

    @ViewBuilder private var status: some View {
        if preferences.saving {
            HStack(spacing: 7) {
                ProgressView().controlSize(.small).accessibilityHidden(true)
                Text("Saving…").font(.system(size: 12, weight: .medium))
            }
        } else if let failure = preferences.saveFailure {
            Text(Self.explain(failure)).font(.system(size: 11)).foregroundStyle(.orange)
                .fixedSize(horizontal: false, vertical: true)
        } else if preferences.saved {
            Label("Saved. The next recording uses these settings.", systemImage: "checkmark")
                .font(.system(size: 11, weight: .medium)).foregroundStyle(.secondary)
        }
    }

    /// Codes from `settings set`; validation names a field, never a value.
    static func explain(_ code: String) -> String {
        if code.hasPrefix("config_invalid") {
            if code.contains("vocabulary") {
                return "A vocabulary term is not allowed (at most 200 terms of 100 characters, no control characters)."
            }
            return "These settings are not valid: \(code.dropFirst("config_invalid: ".count))."
        }
        return Preferences.explain(code)
    }

    private func field<Content: View>(_ label: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(label).font(.system(size: 11, weight: .medium)).foregroundStyle(.secondary)
            content()
        }
    }
}
