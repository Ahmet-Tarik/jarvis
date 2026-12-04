// Push-to-talk for the desk app: record from the microphone, transcribe locally (voice/transcribe.sh, whisper.cpp),
// hand the text back to the page. Audio never leaves this Mac; the recording is deleted after transcription.
import AVFoundation
import Foundation

enum Mic {
    private static var recorder: AVAudioRecorder?
    private static var file: URL?

    /// Start recording. Returns nil on success, or a message for Kullanıcı.
    static func start(_ done: @escaping (String?) -> Void) {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: done(begin())
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .audio) { ok in
                DispatchQueue.main.async { done(ok ? begin() : "Mikrofon izni verilmedi.") }
            }
        default: done("Mikrofon izni kapalı: Sistem Ayarları > Gizlilik ve Güvenlik > Mikrofon > JARVIS.")
        }
    }

    private static func begin() -> String? {
        let url = URL(fileURLWithPath: NSTemporaryDirectory() + "jarvis-mic-\(UUID().uuidString).wav")
        let settings: [String: Any] = [AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 16000, AVNumberOfChannelsKey: 1,
                                       AVLinearPCMBitDepthKey: 16, AVLinearPCMIsFloatKey: false]
        guard let r = try? AVAudioRecorder(url: url, settings: settings), r.record(forDuration: 90) else { return "Kayıt başlatılamadı." }
        recorder = r; file = url
        return nil
    }

    /// Stop and transcribe. Calls back on the main queue with the text (empty if nothing was understood).
    static func stop(_ done: @escaping (String) -> Void) {
        guard let r = recorder, let url = file else { done(""); return }
        r.stop(); recorder = nil; file = nil
        DispatchQueue.global(qos: .userInitiated).async {
            let (out, _) = run([root + "/voice/transcribe.sh", url.path])
            try? FileManager.default.removeItem(at: url)
            let text = out.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: "\n", with: " ")
            DispatchQueue.main.async { done(text) }
        }
    }
}
