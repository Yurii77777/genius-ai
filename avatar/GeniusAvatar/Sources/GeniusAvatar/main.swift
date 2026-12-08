// GeniusAvatar — a borderless, always-on-top macOS window with the agent's abstract 3D face.
//   GeniusAvatar --model <female.glb> [--model <male.glb>] --voice-run <dir> [--look cyan|pink|blue|green] [--pid-file <file>] [--snapshot <file.png>]
// The head's own mesh as a glowing wireframe with a rim light and slow scan lines, in four looks, switched with
// the keys 1 2 3 4 or the right-click menu: the first --model (female) in cyan or pink, the second (male) in blue
// or bright green. With one --model every look shows it.
// It blinks every few seconds. While <dir>/speaking.json exists (its pid alive, younger than 60 s) the mouth
// follows the line: the timeline the record names (<dir>/visemes.json, read from the line's sound by
// voice/lib/visemes.py) drives jaw, funnel, pucker, stretch and upper lip from the record's `since`; a line with no
// timeline (macOS `say`) cycles through the model's visemes. The head sways and breathes slowly; the view renders at 20 fps
// idle and 30 fps while speaking. Drag the window by the avatar; right click → the looks, Quit.
// A sidecar <file>.json next to the model names the morph targets (see avatar/README.md).
import AppKit
import Carbon.HIToolbox
import GLTFKit2
import SceneKit
import simd

// MARK: - Settings

enum LookKind: String, CaseIterable {
    case cyan, pink, blue, green
    var title: String { ["cyan": "Female · Cyan", "pink": "Female · Pink", "blue": "Male · Blue", "green": "Male · Green"][rawValue]! }
    var key: String { String((LookKind.allCases.firstIndex(of: self) ?? 0) + 1) }
    /// The character it shows: 0 the first --model (female), 1 the second (male).
    var character: Int { self == .cyan || self == .pink ? 0 : 1 }
    var tint: (CGFloat, CGFloat, CGFloat) {
        switch self {
        case .cyan: return (0.45, 0.82, 1.0)
        case .pink: return (1.0, 0.28, 0.66)
        case .blue: return (0.30, 0.55, 1.0)
        case .green: return (0.25, 1.0, 0.28)
        }
    }
}

struct Options {
    var models: [URL]           // the characters, the first one shown first
    var voiceRun: URL
    var look: LookKind = .cyan
    var snapshot: URL?          // a check without screen recording: the rendered view, 2.5 s after start
    var pidFile: URL?           // holds this process's pid while the window is open (avatar/run status|stop read it)
    var dockWidth: Double = 340 // the width of Herdr's right column (layout `genius`): the avatar sits at its top
    var dockShare: Double = 0.5 // the share of Herdr's height it takes there (the panel leaves the same share free)
    var dockWidthShare: Double? // the column's share of Herdr's width (layout by weight); wins over dockWidth

    static let usage = "usage: GeniusAvatar --model <file.glb> [--model <another.glb>…] --voice-run <dir> [--look cyan|pink|blue|green]"

    static func parse() -> Options {
        var models: [String] = []
        var voiceRun: String?
        var look = LookKind.cyan
        var snapshot: String?
        var pidFile: String?
        var dockWidth = 340.0, dockShare = 0.5
        var dockWidthShare: Double?
        var args = CommandLine.arguments.dropFirst().makeIterator()
        while let arg = args.next() {
            switch arg {
            case "--model": if let m = args.next() { models.append(m) }
            case "--voice-run": voiceRun = args.next()
            case "--look":
                let v = args.next() ?? ""
                guard let l = LookKind(rawValue: v) else { fail("unknown look \(v); \(usage)") }
                look = l
            case "--snapshot": snapshot = args.next()
            case "--pid-file": pidFile = args.next()
            case "--dock-width": dockWidth = Double(args.next() ?? "") ?? 340
            case "--dock-share": dockShare = Double(args.next() ?? "") ?? 0.5
            case "--dock-width-share": dockWidthShare = Double(args.next() ?? "")
            default: fail("unknown argument \(arg); \(usage)")
            }
        }
        guard !models.isEmpty, let voiceRun else { fail(usage) }
        return Options(models: models.map { URL(fileURLWithPath: $0) }, voiceRun: URL(fileURLWithPath: voiceRun), look: look,
                       snapshot: snapshot.map { URL(fileURLWithPath: $0) }, pidFile: pidFile.map { URL(fileURLWithPath: $0) },
                       dockWidth: dockWidth, dockShare: dockShare, dockWidthShare: dockWidthShare)
    }
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(("GeniusAvatar: " + message + "\n").data(using: .utf8)!)
    exit(1)
}

func note(_ message: String) {
    FileHandle.standardError.write(("GeniusAvatar: " + message + "\n").data(using: .utf8)!)
}

/// The face of a mood: ARKit expression shapes and their weights. The mood file gives calm, amber or red;
/// a merge or a release of the feed (voice/run/avatar-joy) gives joy for a few seconds.
enum Expression {
    static let shapes = ["browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
                         "cheekSquintLeft", "cheekSquintRight", "eyeSquintLeft", "eyeSquintRight", "eyeWideLeft",
                         "eyeWideRight", "mouthFrownLeft", "mouthFrownRight", "mouthSmileLeft", "mouthSmileRight",
                         // the gaze (not a mood's face): set by the cursor every motion tick
                         "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight",
                         "eyeLookOutLeft", "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight"]
    static let faces: [String: [String: CGFloat]] = [
        // at ease: the hint of a smile
        "calm": ["mouthSmileLeft": 0.14, "mouthSmileRight": 0.14],
        // something waits for you: one brow up, eyes a little wider
        "amber": ["browInnerUp": 0.5, "browOuterUpLeft": 0.95, "browOuterUpRight": 0.2,
                  "eyeWideLeft": 0.3, "eyeWideRight": 0.2],
        // something fell: a frown
        "red": ["browDownLeft": 0.9, "browDownRight": 0.9, "browInnerUp": 0.3,
                "mouthFrownLeft": 0.6, "mouthFrownRight": 0.6, "eyeSquintLeft": 0.3, "eyeSquintRight": 0.3],
        // merged or released: a real smile
        "joy": ["mouthSmileLeft": 0.8, "mouthSmileRight": 0.8, "cheekSquintLeft": 0.45, "cheekSquintRight": 0.45,
                "eyeSquintLeft": 0.22, "eyeSquintRight": 0.22, "browInnerUp": 0.1],
    ]
}

/// <model>.json: which morph targets blink and which shape the mouth. A target is its index or its name.
struct Rig: Decodable {
    enum Target: Decodable {
        case index(Int), name(String)
        init(from decoder: Decoder) throws {
            let c = try decoder.singleValueContainer()
            if let i = try? c.decode(Int.self) { self = .index(i) } else { self = .name(try c.decode(String.self)) }
        }
    }
    var blink: [Target] = []
    var mouth: [Target] = []            // the fallback loop when a line has no timeline (macOS `say`)
    var speech: [String: [Target]] = [:]    // a timeline channel (jaw, funnel, pucker, stretch, upper) → its targets
    var face: [String: [Target]] = [:]      // an ARKit expression shape (browDownLeft, mouthSmileLeft, …) → its targets
    var focus: String?          // node to frame, e.g. the head bone
    var facing: Float = 1       // +1: the model looks toward +Z (glTF); -1: toward -Z (VRM 0.x)
    var distance: Float = 1.0   // camera distance from the focus, in model units (metres)
    var lift: Float = 0         // camera height above the focus
    var pose: [String: [Float]] = [:]   // node → extra rotation in degrees (x, y, z), e.g. arms down from a T-pose
    var hide: [String] = []     // materials whose parts are not drawn
    var name: String?           // the character's name in the menu (default: the file's name)
    var cards: Cards?           // parts cut out by a texture's alpha (hair and lashes as cards)

    struct Cards: Decodable {
        var material: String    // the material of the card parts
        var texture: String     // a picture with alpha, next to the model
    }

    init(blink: [Target], mouth: [Target]) { self.blink = blink; self.mouth = mouth }

    /// Every key is optional: a missing one keeps its default.
    init(from decoder: Decoder) throws {
        enum K: String, CodingKey { case blink, mouth, speech, face, focus, facing, distance, lift, pose, hide, name, cards }
        let c = try decoder.container(keyedBy: K.self)
        blink = try c.decodeIfPresent([Target].self, forKey: .blink) ?? []
        mouth = try c.decodeIfPresent([Target].self, forKey: .mouth) ?? []
        speech = try c.decodeIfPresent([String: [Target]].self, forKey: .speech) ?? Rig.arkitSpeech
        face = try c.decodeIfPresent([String: [Target]].self, forKey: .face) ?? Rig.arkitFace
        focus = try c.decodeIfPresent(String.self, forKey: .focus)
        facing = try c.decodeIfPresent(Float.self, forKey: .facing) ?? 1
        distance = try c.decodeIfPresent(Float.self, forKey: .distance) ?? 1
        lift = try c.decodeIfPresent(Float.self, forKey: .lift) ?? 0
        pose = try c.decodeIfPresent([String: [Float]].self, forKey: .pose) ?? [:]
        hide = try c.decodeIfPresent([String].self, forKey: .hide) ?? []
        name = try c.decodeIfPresent(String.self, forKey: .name)
        cards = try c.decodeIfPresent(Cards.self, forKey: .cards)
    }

    /// The timeline's channels by ARKit names, when the sidecar names none.
    static let arkitSpeech: [String: [Target]] = [
        "jaw": [.name("jawOpen")], "funnel": [.name("mouthFunnel")], "pucker": [.name("mouthPucker")],
        "stretch": [.name("mouthStretchLeft"), .name("mouthStretchRight")],
        "upper": [.name("mouthUpperUpLeft"), .name("mouthUpperUpRight")],
    ]

    /// The expression shapes by ARKit names, when the sidecar names none.
    static let arkitFace: [String: [Target]] = Dictionary(uniqueKeysWithValues: Expression.shapes.map { ($0, [.name($0)]) })

    /// Without a sidecar: ARKit and common viseme names.
    static let byName: Rig = {
        var r = Rig(blink: [.name("eyeBlinkLeft"), .name("eyeBlinkRight"), .name("Blink"), .name("blink")],
                    mouth: [.name("jawOpen"), .name("viseme_aa"), .name("viseme_O"), .name("viseme_E"), .name("mouthOpen")])
        r.speech = arkitSpeech
        r.face = arkitFace
        return r
    }()

    static func load(beside model: URL) -> Rig {
        let url = model.deletingPathExtension().appendingPathExtension("json")
        guard let data = try? Data(contentsOf: url) else { return .byName }
        do { return try JSONDecoder().decode(Rig.self, from: data) } catch { fail("\(url.path): \(error)") }
    }
}

// MARK: - Face: one logical shape ("blink", a viseme) as a setter

/// A face split into several primitives carries one SCNMorpher per primitive.
struct Shape {
    var set: (CGFloat) -> Void
}

/// (morpher, target index) pairs of one rig target over all morphers.
func resolve(_ target: Rig.Target, in morphers: [SCNMorpher]) -> [(SCNMorpher, Int)] {
    var parts: [(SCNMorpher, Int)] = []
    for m in morphers {
        switch target {
        case .index(let i) where i < m.targets.count:
            parts.append((m, i))
        case .name(let name):
            if let i = m.targets.firstIndex(where: { $0.name == name }) { parts.append((m, i)) }
        default: break
        }
    }
    return parts
}

func turn(_ angle: CGFloat, _ x: CGFloat, _ y: CGFloat, _ z: CGFloat) -> SCNQuaternion {
    SCNQuaternion(x * sin(angle / 2), y * sin(angle / 2), z * sin(angle / 2), cos(angle / 2))
}

// MARK: - Shaders (SceneKit shader modifiers, Metal)

let holoSurface = """
#pragma arguments
float fadeTop;
float fadeBottom;
float speak;
float3 tint;
#pragma body
float3 wp = (scn_frame.inverseViewTransform * float4(_surface.position, 1.0)).xyz;
float3 v = normalize(-_surface.position);
float facing = abs(dot(normalize(_surface.normal), v));
float rim = pow(1.0 - facing, 2.0);
float scan = 0.72 + 0.28 * sin(wp.y * 520.0 - scn_frame.time * 2.4);
float band = smoothstep(0.0, 0.02, fract(wp.y * 3.0 - scn_frame.time * 0.12)) * 0.3 + 0.7;
float fade = smoothstep(fadeBottom, fadeTop, wp.y);
float a = (0.16 + 0.95 * rim) * scan * band * fade * (1.0 + 0.35 * speak);
_output.color = float4(tint * a, a);
"""

/// Hair and lashes: the cards' own alpha, glowing, no wireframe.
let holoCards = """
#pragma arguments
float fadeTop;
float fadeBottom;
float speak;
float3 tint;
#pragma body
float3 wp = (scn_frame.inverseViewTransform * float4(_surface.position, 1.0)).xyz;
float4 tex = _surface.diffuse;
float strand = dot(tex.rgb, float3(0.3, 0.59, 0.11));
float cut = smoothstep(0.2, 0.8, tex.a) * (0.25 + 1.6 * strand);
float scan = 0.72 + 0.28 * sin(wp.y * 520.0 - scn_frame.time * 2.4);
float fade = smoothstep(fadeBottom, fadeTop, wp.y);
float a = cut * 0.6 * scan * fade * (1.0 + 0.35 * speak);
_output.color = float4(tint * a, a);
"""

/// The hologram's hidden twin: writes depth only, 3 mm inside the skin, so the far side, the teeth
/// and the eyeballs' backs do not show through the wireframe.
let occluderGeometry = """
#pragma body
_geometry.position.xyz -= _geometry.normal * 0.003;
"""

// MARK: - The mouth's timeline (voice/run/visemes.json, written by voice/lib/visemes.py)

/// A spoken line's mouth, read from its sound: channel → 0…100 per frame at `fps`, frame 0 at the record's `since`.
struct Timeline {
    static let channels = ["jaw", "funnel", "pucker", "stretch", "upper"]
    var fps: Double
    var values: [String: [Float]]

    /// The file named by speaking.json, only when it belongs to that line.
    static func load(_ url: URL, line: String) -> Timeline? {
        guard let data = try? Data(contentsOf: url),
              let rec = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              rec["line"] as? String == line, let fps = (rec["fps"] as? NSNumber)?.doubleValue, fps > 0 else { return nil }
        var values: [String: [Float]] = [:]
        for name in channels { values[name] = (rec[name] as? [NSNumber])?.map { $0.floatValue / 100 } ?? [] }
        return Timeline(fps: fps, values: values)
    }

    /// The channel at `t` seconds, between two frames; 0 before and after the line.
    func value(_ name: String, at t: Double) -> Float {
        guard let v = values[name], !v.isEmpty, t >= 0 else { return 0 }
        let f = t * fps
        let i = Int(f)
        guard i < v.count else { return 0 }
        let next = i + 1 < v.count ? v[i + 1] : 0
        return v[i] + (next - v[i]) * Float(f - Double(i))
    }
}

/// The line now playing: when it started and, for a synthesised voice, its mouth.
struct Speech: Equatable {
    var since: Double
    var line: String?
    var timeline: Timeline?
    static func == (a: Speech, b: Speech) -> Bool { a.since == b.since && a.line == b.line }
}

// MARK: - The view

final class AvatarView: SCNView {
    var onKey: ((String) -> Void)?
    var onDoubleClick: (() -> Void)?
    var onClick: (() -> Void)?
    private var pendingClick: DispatchWorkItem?
    var menuItems: (() -> [NSMenuItem])?
    override var acceptsFirstResponder: Bool { true }
    override var mouseDownCanMoveWindow: Bool { true }
    /// A click (no drag, no second click within the double-click time): onClick. A double click: onDoubleClick.
    override func mouseDown(with event: NSEvent) {
        pendingClick?.cancel()
        if event.clickCount == 2 { onDoubleClick?(); return }
        let before = window?.frame.origin
        window?.makeKey(); window?.performDrag(with: event)
        guard window?.frame.origin == before else { return }
        let click = DispatchWorkItem { [weak self] in self?.onClick?() }
        pendingClick = click
        DispatchQueue.main.asyncAfter(deadline: .now() + NSEvent.doubleClickInterval, execute: click)
    }
    override func keyDown(with event: NSEvent) { onKey?(event.charactersIgnoringModifiers ?? "") }
    override func rightMouseDown(with event: NSEvent) {
        let menu = NSMenu()
        for item in menuItems?() ?? [] { menu.addItem(item) }
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        NSMenu.popUpContextMenu(menu, with: event, for: self)
    }
}

final class KeyWindow: NSWindow {
    override var canBecomeKey: Bool { true }
}

final class Avatar: NSObject {
    let view: AvatarView
    private(set) var look: LookKind
    private let scene: SCNScene
    private let stage = SCNNode()           // sways and breathes around the head
    private let head = SCNNode()            // turns toward the cursor and nods with the speech, inside the sway
    private let modelRoot = SCNNode()       // the glTF scene, drawn as the hologram
    private let rig: Rig
    private var morphers: [SCNMorpher] = []
    private var rigTargets: [[(SCNMorpher, Int)]] = []   // blink targets, then mouth targets, then speech targets
    private var speechSlots: [(String, Int)] = []          // a timeline channel → its place in rigTargets
    private var speechShapes: [String: [Shape]] = [:]
    private var faceSlots: [(String, Int)] = []            // an expression shape → its place in rigTargets
    private var faceShapes: [String: [Shape]] = [:]
    private var current: Speech?
    /// afplay starts sounding a little after the record is written: the mouth waits for it.
    private let audioDelay = 0.08
    private var hidden: Set<String>
    private var hiddenNodes: [SCNNode] = []
    private var cardNodes: [SCNNode] = []
    private var wireNodes: [SCNNode] = []
    private var occluders: [SCNNode] = []
    private var cardImage: NSImage?
    private var twins: [(SCNMorpher, SCNMorpher)] = []    // a morpher of the model → its occluder's own copy
    private var holoCardMaterial = SCNMaterial()
    private var occluderMaterial = SCNMaterial()
    private var focus = SIMD3<Float>(0, 0, 0)
    private var fadeTop: Float = 0
    private var fadeBottom: Float = 0
    private var holoMaterial = SCNMaterial()

    private var blink: [Shape] = []
    private var mouth: [Shape] = []
    private var tick: Timer?            // runs only during a blink or speech
    private var blinkAt = Date()
    private var blinkStart: Date?
    private var speaking = false
    private var speechStart = Date()

    init(model: URL, rig: Rig, look: LookKind, frame: NSRect) {
        self.rig = rig
        self.look = look
        hidden = Set(rig.hide)
        let asset: GLTFAsset
        do { asset = try GLTFAsset(url: model, options: [:]) } catch { fail("\(model.path): \(error)") }
        guard let loaded = GLTFSCNSceneSource(asset: asset).defaultScene else { fail("\(model.path): no scene") }

        scene = SCNScene()
        view = AvatarView(frame: frame, options: [SCNView.Option.preferredRenderingAPI.rawValue: SCNRenderingAPI.metal.rawValue])
        super.init()

        for child in loaded.rootNode.childNodes { modelRoot.addChildNode(child) }
        loaded.rootNode.enumerateHierarchy { node, _ in if let m = node.morpher { morphers.append(m) } }
        modelRoot.enumerateHierarchy { node, _ in if let m = node.morpher { if !morphers.contains(where: { $0 === m }) { morphers.append(m) } } }
        rigTargets = (rig.blink + rig.mouth).map { resolve($0, in: morphers) }
        for name in Timeline.channels {
            for target in rig.speech[name] ?? [] {
                let parts = resolve(target, in: morphers)
                guard !parts.isEmpty else { continue }
                speechSlots.append((name, rigTargets.count))
                rigTargets.append(parts)
            }
        }
        for name in Expression.shapes {
            for target in rig.face[name] ?? [] {
                let parts = resolve(target, in: morphers)
                guard !parts.isEmpty else { continue }
                faceSlots.append((name, rigTargets.count))
                rigTargets.append(parts)
            }
        }
        for m in morphers { m.unifiesNormals = true }

        for (name, deg) in rig.pose where deg.count == 3 {
            guard let node = modelRoot.childNode(withName: name, recursively: true) else { continue }
            let r = deg.map { CGFloat($0) * .pi / 180 }
            node.localRotate(by: turn(r[2], 0, 0, 1))
            node.localRotate(by: turn(r[1], 0, 1, 0))
            node.localRotate(by: turn(r[0], 1, 0, 0))
        }

        // The head bone (or the top of the bounds) is the centre of the frame and the sway.
        let inner = SCNNode()
        inner.addChildNode(modelRoot)
        scene.rootNode.addChildNode(inner)
        if let name = rig.focus, let node = modelRoot.childNode(withName: name, recursively: true) {
            focus = SIMD3<Float>(node.simdWorldPosition)
        } else {
            let (lo, hi) = modelRoot.boundingBox
            focus = SIMD3<Float>(Float(lo.x + hi.x) / 2, Float(hi.y - (hi.y - lo.y) * 0.1), Float(lo.z + hi.z) / 2)
        }
        // The body fades out below the chin (the head bone sits at the top of the neck): a bust of light.
        fadeTop = focus.y - 0.02
        fadeBottom = focus.y - 0.11
        inner.removeFromParentNode()
        stage.simdPosition = focus
        inner.simdPosition = -focus
        head.addChildNode(inner)
        stage.addChildNode(head)
        scene.rootNode.addChildNode(stage)

        view.scene = scene
        view.backgroundColor = .clear
        view.antialiasingMode = .multisampling4X
        view.preferredFramesPerSecond = 20
        view.rendersContinuously = true
        view.isPlaying = true
        view.allowsCameraControl = false

        if let cards = rig.cards {
            let url = model.deletingLastPathComponent().appendingPathComponent(cards.texture)
            guard let image = NSImage(contentsOf: url) else { fail("\(url.path): no picture") }
            cardImage = image
        }
        makeMaterials()
        // Parts with a hidden material stay hidden; cards glow by their alpha; the rest is wireframe.
        var meshes: [SCNNode] = []
        modelRoot.enumerateHierarchy { node, _ in
            guard let g = node.geometry else { return }
            let names = Set(g.materials.compactMap(\.name))
            if !names.isDisjoint(with: hidden) { node.isHidden = true; hiddenNodes.append(node); return }
            if let cards = rig.cards, names.contains(cards.material) {
                cardNodes.append(node)
                g.materials = g.materials.map { _ in holoCardMaterial }
                return
            }
            g.materials = g.materials.map { _ in holoMaterial }
            meshes.append(node)
        }
        wireNodes = meshes
        for node in meshes { addOccluder(of: node) }
        frameCamera()
        idleMotion()
        startMotion()
        apply(look)
        scheduleBlink()
    }

    // MARK: looks

    private func tint(_ m: SCNMaterial, _ r: CGFloat, _ g: CGFloat, _ b: CGFloat) {
        m.setValue(NSValue(scnVector3: SCNVector3(r, g, b)), forKey: "tint")
    }

    private func additive(_ m: SCNMaterial) {
        m.lightingModel = .constant
        m.diffuse.contents = NSColor.black
        m.blendMode = .add
        m.writesToDepthBuffer = false
        m.readsFromDepthBuffer = false
        m.isDoubleSided = false
    }

    /// A depth-only copy of a mesh drawn first, so the wireframe shows only its near side.
    private func addOccluder(of node: SCNNode) {
        guard let g = node.geometry?.copy() as? SCNGeometry else { return }
        let twin = node.clone()
        for child in twin.childNodes { child.removeFromParentNode() }
        g.materials = [occluderMaterial]
        twin.geometry = g
        twin.renderingOrder = -10
        node.parent?.addChildNode(twin)
        occluders.append(twin)
        if let m = node.morpher, let t = twin.morpher, m !== t { twins.append((m, t)) }
    }

    /// The alpha of the cards' picture, row by row from the top (glTF's texture origin).
    private func makeMaterials() {
        occluderMaterial.colorBufferWriteMask = []
        occluderMaterial.writesToDepthBuffer = true
        occluderMaterial.readsFromDepthBuffer = true
        occluderMaterial.isDoubleSided = false
        occluderMaterial.shaderModifiers = [.geometry: occluderGeometry]

        additive(holoCardMaterial)
        holoCardMaterial.readsFromDepthBuffer = true
        holoCardMaterial.isDoubleSided = true
        holoCardMaterial.diffuse.contents = cardImage
        holoCardMaterial.shaderModifiers = [.fragment: holoCards]
        holoCardMaterial.setValue(fadeTop, forKey: "fadeTop")
        holoCardMaterial.setValue(fadeBottom, forKey: "fadeBottom")
        holoCardMaterial.setValue(Float(0), forKey: "speak")
        tint(holoCardMaterial, 0.45, 0.82, 1.0)

        additive(holoMaterial)
        holoMaterial.readsFromDepthBuffer = true
        holoMaterial.fillMode = .lines
        holoMaterial.shaderModifiers = [.fragment: holoSurface]
        holoMaterial.setValue(fadeTop, forKey: "fadeTop")
        holoMaterial.setValue(fadeBottom, forKey: "fadeBottom")
        holoMaterial.setValue(Float(0), forKey: "speak")
        tint(holoMaterial, 0.45, 0.82, 1.0)
    }

    // MARK: mood: the hologram as a traffic light (voice/run/avatar-mood, written by bin/genius nudge)

    private var mood = "calm"
    private var shown: (CGFloat, CGFloat, CGFloat)?
    private var fade: Timer?

    private func moodTint() -> (CGFloat, CGFloat, CGFloat) {
        switch mood {
        case "amber": return (1.0, 0.62, 0.12)
        case "red": return (1.0, 0.18, 0.22)
        default: return look.tint
        }
    }

    // Blend the tint to the mood's color over 1.2 s.
    private func showMood(animated: Bool = true) {
        let to = moodTint()
        let from = shown ?? to
        fade?.invalidate()
        guard animated else { shown = to; tint(holoMaterial, to.0, to.1, to.2); tint(holoCardMaterial, to.0, to.1, to.2); return }
        var step = 0.0
        fade = Timer.scheduledTimer(withTimeInterval: 1.0 / 30, repeats: true) { [weak self] t in
            guard let self else { t.invalidate(); return }
            step = min(1, step + 1.0 / 36)
            let k = CGFloat(step * step * (3 - 2 * step))
            let c = (from.0 + (to.0 - from.0) * k, from.1 + (to.1 - from.1) * k, from.2 + (to.2 - from.2) * k)
            self.shown = c
            self.tint(self.holoMaterial, c.0, c.1, c.2)
            self.tint(self.holoCardMaterial, c.0, c.1, c.2)
            if step >= 1 { t.invalidate() }
        }
    }

    func setMood(_ m: String) {
        guard m != mood, ["calm", "amber", "red"].contains(m) else { return }
        mood = m
        showMood()
        if joyUntil == nil { showFace(mood) }
    }

    // MARK: face: the mood as an expression, blended over 0.9 s; joy holds 3.5 s and returns to the mood

    private var faceNow: [String: CGFloat] = [:]
    private var faceFade: Timer?
    private var joyUntil: Date?
    private var joySeen = Date().timeIntervalSince1970    // a merge before the window opened does not smile

    private func showFace(_ name: String, over seconds: Double = 0.9, then: (() -> Void)? = nil) {
        showFaceMap(Expression.faces[name] ?? [:], over: seconds, then: then)
    }

    private func showFaceMap(_ to: [String: CGFloat], over seconds: Double = 0.9, then: (() -> Void)? = nil) {
        let from = faceNow
        let keys = Set(from.keys).union(to.keys)
        faceFade?.invalidate()
        var step = 0.0
        faceFade = Timer.scheduledTimer(withTimeInterval: 1.0 / 30, repeats: true) { [weak self] t in
            guard let self else { t.invalidate(); return }
            step = min(1, step + 1.0 / (30 * seconds))
            let k = CGFloat(step * step * (3 - 2 * step))
            for key in keys {
                let w = (from[key] ?? 0) + ((to[key] ?? 0) - (from[key] ?? 0)) * k
                self.faceNow[key] = w
                for s in self.faceShapes[key] ?? [] { s.set(w) }
            }
            if step >= 1 { t.invalidate(); then?() }
        }
    }

    /// A click heard: the brows go up for a moment, then back to the mood.
    func ack() {
        guard joyUntil == nil else { return }
        showFace("amber", over: 0.25) { [weak self] in
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) { guard let self, self.joyUntil == nil else { return }; self.showFace(self.mood, over: 0.8) }
        }
    }

    /// Nobody can see the window (covered, another space, the screen locked): no frames and no motion.
    func sleep(_ on: Bool) {
        guard on == view.isPlaying else { return }
        view.isPlaying = !on
        view.rendersContinuously = !on
        if on { motion?.invalidate(); motion = nil; stage.isPaused = true } else { stage.isPaused = false; startMotion() }
    }

    func previewFace(_ name: String) { joyUntil = name == "joy" ? .distantFuture : nil; showFace(name, over: 0.3) }

    /// The epoch of the newest merge or release (voice/run/avatar-joy): a new one smiles once.
    func setJoy(_ epoch: Double) {
        defer { joySeen = max(joySeen, epoch) }
        guard epoch > joySeen else { return }
        joyUntil = Date().addingTimeInterval(4.5)
        showFace("joy", over: 0.6) { [weak self] in
            DispatchQueue.main.asyncAfter(deadline: .now() + 3.5) {
                guard let self else { return }
                self.joyUntil = nil
                self.showFace(self.mood, over: 1.2)
            }
        }
    }

    func apply(_ kind: LookKind) {
        for s in blink + mouth + speechShapes.values.flatMap({ $0 }) + faceShapes.values.flatMap({ $0 }) { s.set(0) }
        speechShapes = [:]
        look = kind
        showMood(animated: false)
        blink = rigTargets.prefix(rig.blink.count).compactMap(morphShape)
        mouth = rigTargets[rig.blink.count..<(rig.blink.count + rig.mouth.count)].compactMap(morphShape)
        for (name, slot) in speechSlots { if let s = morphShape(rigTargets[slot]) { speechShapes[name, default: []].append(s) } }
        faceShapes = [:]
        for (name, slot) in faceSlots { if let s = morphShape(rigTargets[slot]) { faceShapes[name, default: []].append(s) } }
        for (name, w) in faceNow { for s in faceShapes[name] ?? [] { s.set(w) } }
        if faceNow.isEmpty { showFace(joyUntil == nil ? mood : "joy", over: 0.5) }
        if blink.isEmpty { note("no blink target found") }
        if mouth.isEmpty { note("no mouth target found") }
        setSpeakUniform()
    }

    private func morphShape(_ parts: [(SCNMorpher, Int)]) -> Shape? {
        guard !parts.isEmpty else { return nil }
        let all = parts + parts.compactMap { m, i in twins.first { $0.0 === m }.map { ($0.1, i) } }
        return Shape { w in for (m, i) in all { m.setWeight(w, forTargetAt: i) } }
    }

    // MARK: camera and motion

    private func frameCamera() {
        let aim = SCNVector3(CGFloat(focus.x), CGFloat(focus.y + rig.lift), CGFloat(focus.z))
        let camera = SCNNode()
        camera.camera = SCNCamera()
        camera.camera!.fieldOfView = 30
        camera.camera!.zNear = 0.05
        camera.position = SCNVector3(aim.x, aim.y, aim.z + CGFloat(rig.distance * rig.facing))
        camera.eulerAngles = SCNVector3(0, rig.facing < 0 ? CGFloat.pi : 0, 0)
        scene.rootNode.addChildNode(camera)
        view.pointOfView = camera
        note(String(format: "focus (%.2f %.2f %.2f), %d morphers", focus.x, focus.y, focus.z, morphers.count))
    }

    /// A breath (±2 mm, 4.5 s). The head's own life (wander, glances, micro-expressions) is in motionStep.
    private func idleMotion() {
        let sway = SCNAction.sequence([
            .rotateTo(x: 0, y: 0.16, z: 0, duration: 7, usesShortestUnitArc: true),
            .rotateTo(x: 0, y: -0.16, z: 0, duration: 7, usesShortestUnitArc: true),
        ])
        sway.timingMode = .easeInEaseOut
        let up = SCNAction.moveBy(x: 0, y: 0.002, z: 0, duration: 2.25)
        up.timingMode = .easeInEaseOut
        _ = sway   // the metronome sway is gone (the owner's word of 2026-12-08): the gaze wanders on its own
        stage.runAction(.repeatForever(.sequence([up, up.reversed()])))
    }

    // MARK: gaze and nods: the eyes and the head follow the cursor; the head nods with the line's loud syllables

    private var motion: Timer?
    private var gazeNow = CGPoint.zero
    private var wander = CGPoint.zero
    private var wanderAt = Date()
    private var glance: CGPoint?
    private var glanceUntil = Date.distantPast
    private var idleNext = Date().addingTimeInterval(.random(in: 12...25))
    private var lastIdle = ""
    private var nodEnv: CGFloat = 0
    private var nodHold: CGFloat = 0

    /// 20 times a second, cheap: one read of the cursor and a few weights.
    func startMotion() {
        motion?.invalidate()
        motion = Timer.scheduledTimer(withTimeInterval: 1.0 / 20, repeats: true) { [weak self] _ in self?.motionStep() }
        motion?.tolerance = 0.01
    }

    private func motionStep() {
        let now = Date()
        // Its own gaze, not the cursor's (the owner's word: «автономний», not a puppy): a slow wander every
        // 6–12 s, and now and then a moment of life (idleMoment).
        if now >= wanderAt {
            wander = CGPoint(x: .random(in: -0.25...0.25), y: .random(in: -0.12...0.12))
            wanderAt = now.addingTimeInterval(.random(in: 6...12))
        }
        if now >= idleNext { idleMoment(now) }
        var target = now < glanceUntil ? (glance ?? wander) : wander
        // GENIUS_AVATAR_GAZE="x,y" (-1…1): a check holds the gaze there
        if let g = ProcessInfo.processInfo.environment["GENIUS_AVATAR_GAZE"]?.split(separator: ",").compactMap({ Double($0) }),
           g.count == 2 { target = CGPoint(x: g[0], y: g[1]) }
        let follow: CGFloat = now < glanceUntil ? 0.16 : 0.035
        gazeNow.x += (target.x - gazeNow.x) * follow
        gazeNow.y += (target.y - gazeNow.y) * follow
        // The eyes lead: the screen's right is the face's left.
        let right = max(0, gazeNow.x), left = max(0, -gazeNow.x), up = max(0, gazeNow.y), down = max(0, -gazeNow.y)
        let eyes: [String: CGFloat] = [
            "eyeLookOutLeft": right * 0.75, "eyeLookInRight": right * 0.75,
            "eyeLookInLeft": left * 0.75, "eyeLookOutRight": left * 0.75,
            "eyeLookUpLeft": up * 0.6, "eyeLookUpRight": up * 0.6,
            "eyeLookDownLeft": down * 0.5, "eyeLookDownRight": down * 0.5,
        ]
        for (name, w) in eyes { for s in faceShapes[name] ?? [] { s.set(w) } }
        // The nod: the jaw's loudness, fast up, slow down; a loud syllable dips the head a little.
        var loud: CGFloat = 0
        if speaking {
            if let speech = current, let timeline = speech.timeline {
                loud = CGFloat(timeline.value("jaw", at: now.timeIntervalSince1970 - speech.since - audioDelay))
            } else {
                loud = 0.4 + 0.3 * CGFloat(sin(now.timeIntervalSince(speechStart) * 7))
            }
        }
        nodEnv += (loud - nodEnv) * (loud > nodEnv ? 0.45 : 0.12)
        nodHold += (nodEnv - nodHold) * 0.2
        let talk = speaking ? CGFloat(sin(now.timeIntervalSince(speechStart) * 0.9)) * 0.035 : 0
        let f = CGFloat(rig.facing)
        head.eulerAngles = SCNVector3(-gazeNow.y * 0.14 + nodHold * 0.09,
                                      gazeNow.x * 0.28 * f,
                                      talk + gazeNow.x * 0.03)
    }

    /// A moment of life every 20–60 s while quiet: a glance aside, a half smile, a thought (eyes up, a squint), or a
    /// lift of the brows; never the same twice in a row, never while speaking or smiling for a merge.
    private func idleMoment(_ now: Date) {
        idleNext = now.addingTimeInterval(.random(in: 20...60))
        guard !speaking, joyUntil == nil else { return }
        let kind = ["glance", "smile", "think", "brows"].filter { $0 != lastIdle }.randomElement()!
        lastIdle = kind
        let side: CGFloat = Bool.random() ? 1 : -1
        var extra: [String: CGFloat] = [:]
        var hold = 1.5
        switch kind {
        case "glance":
            glance = CGPoint(x: side * .random(in: 0.6...0.9), y: .random(in: -0.2...0.3))
            glanceUntil = now.addingTimeInterval(.random(in: 1.2...2.2))
            return
        case "smile": extra = ["mouthSmileLeft": 0.35, "mouthSmileRight": 0.3, "cheekSquintLeft": 0.15, "cheekSquintRight": 0.12]
        case "think":
            glance = CGPoint(x: side * 0.4, y: 0.5)
            glanceUntil = now.addingTimeInterval(2.2)
            extra = ["eyeSquintLeft": 0.3, "eyeSquintRight": 0.3, "browDownLeft": 0.2, "browDownRight": 0.2]
            hold = 1.8
        default: extra = ["browInnerUp": 0.35, "eyeWideLeft": 0.12, "eyeWideRight": 0.12]; hold = 1.0
        }
        var face = Expression.faces[mood] ?? [:]
        for (k, v) in extra { face[k] = min(1, (face[k] ?? 0) + v) }
        showFaceMap(face, over: 0.5) { [weak self] in
            DispatchQueue.main.asyncAfter(deadline: .now() + hold) {
                guard let self, self.joyUntil == nil else { return }
                self.showFace(self.mood, over: 0.9)
            }
        }
    }

    // MARK: animation

    private func scheduleBlink() { blinkAt = Date().addingTimeInterval(.random(in: 2.5...6)); arm() }

    private func setSpeakUniform() {
        let v = Float(speaking ? 1 : 0)
        for m in [holoMaterial, holoCardMaterial] { m.setValue(v, forKey: "speak") }
    }

    /// Before this avatar is replaced by another character: no timer or render loop outlives it.
    func stop() {
        tick?.invalidate()
        tick = nil
        motion?.invalidate()
        motion = nil
        stage.removeAllActions()
        view.isPlaying = false
        view.scene = nil
    }

    /// A line starts (or the next one), or the speech ends (nil).
    func setSpeech(_ speech: Speech?) {
        let on = speech != nil
        current = speech
        for s in mouth + speechShapes.values.flatMap({ $0 }) { s.set(0) }
        guard on != speaking else { return }
        speaking = on
        speechStart = Date()
        setSpeakUniform()
        view.preferredFramesPerSecond = on ? 30 : 20
        arm()
    }

    /// The frame timer runs while speaking or blinking; between blinks a one-shot timer waits.
    private func arm() {
        tick?.invalidate()
        let busy = speaking || blinkStart != nil
        tick = Timer.scheduledTimer(withTimeInterval: busy ? 1.0 / 30 : max(0.01, blinkAt.timeIntervalSinceNow), repeats: busy) { [weak self] _ in self?.step() }
        tick?.tolerance = busy ? 0.005 : 0.2
    }

    private func step() {
        let now = Date()
        let busyBefore = speaking || blinkStart != nil
        if blinkStart == nil, now >= blinkAt { blinkStart = now }
        if let start = blinkStart {     // 0 → 1 → 0 in 0.16 s
            let t = now.timeIntervalSince(start) / 0.16
            let w = t < 0.5 ? t * 2 : max(0, 2 - t * 2)
            for s in blink { s.set(CGFloat(w)) }
            if t >= 1 { blinkStart = nil; for s in blink { s.set(0) }; scheduleBlink(); return }
        }
        if speaking {
            if let speech = current, let timeline = speech.timeline {
                let t = now.timeIntervalSince1970 - speech.since - audioDelay
                for (name, shapes) in speechShapes {
                    let w = CGFloat(timeline.value(name, at: t))
                    for s in shapes { s.set(w) }
                }
            } else {
                mouthStep(now.timeIntervalSince(speechStart))
            }
        }
        if busyBefore != (speaking || blinkStart != nil) { arm() }
    }

    /// Without a timeline (macOS `say`): one viseme per syllable (~0.14 s), opening and closing, a varied order.
    private func mouthStep(_ t: TimeInterval) {
        guard !mouth.isEmpty else { return }
        let syllable = t / 0.14
        let n = Int(syllable)
        let phase = syllable - Double(n)
        let open = sin(phase * .pi) * (0.55 + 0.45 * abs(sin(Double(n) * 2.7)))
        let pick = (n * 7 + n / 3) % mouth.count
        for (i, s) in mouth.enumerated() { s.set(i == pick ? CGFloat(open) : 0) }
    }
}

// MARK: - voice/run/speaking.json

/// Watches the voice run directory: speaking.json appears (atomic rename) while a line plays and goes away after.
final class SpeakingWatcher {
    private let dir: URL
    private let onChange: (Speech?) -> Void
    private var source: DispatchSourceFileSystemObject?
    private var recheck: Timer?
    private var speech: Speech?

    init(dir: URL, onChange: @escaping (Speech?) -> Void) {
        self.dir = dir
        self.onChange = onChange
        open()
    }

    private func open() {
        let fd = Darwin.open(dir.path, O_EVTONLY)
        guard fd >= 0 else {              // voice not installed yet: look again in a while
            recheck = Timer.scheduledTimer(withTimeInterval: 10, repeats: false) { [weak self] _ in self?.open() }
            return
        }
        let src = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: [.write, .delete, .rename], queue: .main)
        src.setEventHandler { [weak self] in
            guard let self else { return }
            if src.data.contains(.delete) || src.data.contains(.rename) { src.cancel(); self.source = nil; self.open(); return }
            self.evaluate()
        }
        src.setCancelHandler { close(fd) }
        src.resume()
        source = src
        evaluate()
    }

    /// The record counts while its pid is alive and it is younger than 60 s (the same rule as the panel).
    private func evaluate() {
        recheck?.invalidate()
        recheck = nil
        var now: Speech?
        var until: TimeInterval = 0
        if let data = try? Data(contentsOf: dir.appendingPathComponent("speaking.json")),
           let rec = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let pid = (rec["pid"] as? NSNumber)?.int32Value,
           let since = (rec["since"] as? NSNumber)?.doubleValue {
            let age = Date().timeIntervalSince1970 - since
            let alive = kill(pid, 0) == 0 || errno == EPERM
            if alive && age < 60 { now = Speech(since: since, line: rec["line"] as? String) }
            until = 60 - age
        }
        if now != nil {   // the file can outlive its player (a killed server): check again at most every second
            recheck = Timer.scheduledTimer(withTimeInterval: min(1, max(0.1, until)), repeats: false) { [weak self] _ in self?.evaluate() }
        }
        guard now != speech else { return }
        // a new line: its mouth timeline, when the record names one that belongs to it
        if var line = now, let id = line.line, let data = try? Data(contentsOf: dir.appendingPathComponent("speaking.json")),
           let rec = try? JSONSerialization.jsonObject(with: data) as? [String: Any], let name = rec["visemes"] as? String,
           !name.contains("/") {
            line.timeline = Timeline.load(dir.appendingPathComponent(name), line: id)
            now = line
        }
        speech = now
        onChange(now)
    }
}

// MARK: - App

final class AppDelegate: NSObject, NSApplicationDelegate {
    var window: NSWindow!
    var herdr: NSRect?

    // Herdr's main window in screen coordinates (its largest normal window), nil when Herdr is not running.
    func herdrFrame() -> NSRect? {
        guard let list = CGWindowListCopyWindowInfo([.optionAll, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]],
              let top = NSScreen.screens.first?.frame.height else { return nil }
        var best: CGRect?
        for w in list where (w[kCGWindowOwnerName as String] as? String) == "Herdr" && (w[kCGWindowLayer as String] as? Int) == 0 {
            guard let b = w[kCGWindowBounds as String] as? NSDictionary, let r = CGRect(dictionaryRepresentation: b) else { continue }
            if r.width * r.height > (best.map { $0.width * $0.height } ?? 0) { best = r }
        }
        guard let r = best, r.width > 400, r.height > 300 else { return nil }
        return NSRect(x: r.minX, y: top - r.maxY, width: r.width, height: r.height)     // CG counts from the top
    }

    // The top of Herdr's right column: its width, `dockShare` of Herdr's height.
    func dockRect(_ f: NSRect) -> NSRect {
        let w = options.dockWidthShare.map { (f.width * CGFloat($0)).rounded() } ?? CGFloat(options.dockWidth)
        let h = (f.height * CGFloat(options.dockShare)).rounded()
        return NSRect(x: f.maxX - w, y: f.maxY - h, width: w, height: h)
    }
    var aside = false

    // Herdr in front → the dock (both modes); another app → pinned hides, free stays where it is.
    /// Pinned (the default): the avatar belongs to Herdr. Herdr in front → shown at its dock; another app in front,
    /// Herdr hidden or minimised → hidden with it. Free: it floats where it was put, on top, whatever is in front.
    /// The owner's word of 2026-12-08; switched by the right-click menu or the key P, kept in state/avatar-mode.
    var pinned = true
    var modeFile: URL { options.voiceRun.deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("state/avatar-mode") }

    /// Herdr in front: back to its dock in both modes (a free avatar moved elsewhere comes home too).
    /// Another app in front: pinned hides, free stays where it was put.
    func follow(_ app: NSRunningApplication?) {
        guard let app, app.processIdentifier != getpid() else { return }
        guard app.localizedName == "Herdr" else {
            if pinned { aside = true; window.orderOut(nil) }
            return
        }
        aside = false
        if let now = herdrFrame() {
            herdr = now
            let target = dockRect(now)
            if target != window.frame { window.setFrame(target, display: true, animate: !pinned) }
        }
        window.orderFrontRegardless()
    }

    func setPinned(_ on: Bool) {
        pinned = on
        try? (on ? "pinned\n" : "free\n").write(to: modeFile, atomically: true, encoding: .utf8)
        if on { follow(NSWorkspace.shared.frontmostApplication) } else { aside = false; window.orderFrontRegardless() }
    }

    var avatar: Avatar!
    var watcher: SpeakingWatcher!
    var options: Options!
    var character = -1          // the shown character; none yet
    var speech: Speech?

    var pidFile: URL?
    var term: DispatchSourceSignal?

    var locked = false

    func updateSleep() {
        guard options.snapshot == nil else { return }
        avatar.sleep(locked || !window.occlusionState.contains(.visible))
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        options = Options.parse()
        if let url = options.pidFile {        // removed again on quit, also on SIGTERM (avatar/run stop)
            pidFile = url
            try? "\(getpid())\n".write(to: url, atomically: true, encoding: .utf8)
            signal(SIGTERM, SIG_IGN)
            term = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
            term?.setEventHandler { NSApp.terminate(nil) }
            term?.resume()
        }
        let size = NSSize(width: 320, height: 400)
        let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        // At the top of Herdr's right column, where the panel leaves its top free while the avatar is open;
        // without a Herdr window, bottom right of the screen.
        herdr = herdrFrame()
        let rect = herdr.map(dockRect) ?? NSRect(x: screen.maxX - size.width - 24, y: screen.minY + 56, width: size.width, height: size.height)

        window = KeyWindow(contentRect: rect, styleMask: [.borderless], backing: .buffered, defer: false)
        window.level = .floating
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = false
        window.isMovableByWindowBackground = true
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        window.title = "Genius"

        show(look: options.look)
        window.orderFrontRegardless()
        // Sleep while nobody sees it: the window covered or on another space, or the screen locked.
        NotificationCenter.default.addObserver(forName: NSWindow.didChangeOcclusionStateNotification, object: window,
                                               queue: .main) { [weak self] _ in self?.updateSleep() }
        let dnc = DistributedNotificationCenter.default()
        dnc.addObserver(forName: .init("com.apple.screenIsLocked"), object: nil, queue: .main) { [weak self] _ in
            self?.locked = true; self?.updateSleep()
        }
        dnc.addObserver(forName: .init("com.apple.screenIsUnlocked"), object: nil, queue: .main) { [weak self] _ in
            self?.locked = false; self?.updateSleep()
        }
        // Herdr moved or was resized: follow it. A drag of the avatar itself stays until Herdr moves again.
        Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            guard let self, !self.aside, NSWorkspace.shared.frontmostApplication?.localizedName == "Herdr" || self.pinned,
                  let now = self.herdrFrame(), now != self.herdr else { return }
            self.herdr = now
            self.window.setFrame(self.dockRect(now), display: true)
        }
        // Another app in front: pinned, the avatar hides with Herdr; free, it stays (follow, setPinned).
        // (The owner's words of 2026-12-08.)
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didActivateApplicationNotification,
                                                          object: nil, queue: .main) { [weak self] note in
            let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication
            self?.follow(app)
        }
        pinned = (try? String(contentsOf: modeFile, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines) != "free"
        if options.snapshot == nil { follow(NSWorkspace.shared.frontmostApplication); registerHotKey() }

        if let out = options.snapshot {       // over a dark backdrop, as the light looks on a dark desktop
            avatar.view.backgroundColor = NSColor(red: 0.06, green: 0.07, blue: 0.09, alpha: 1)
            // GENIUS_AVATAR_FACE=calm|amber|red|joy: the check shows that face
            if let face = ProcessInfo.processInfo.environment["GENIUS_AVATAR_FACE"] { avatar.previewFace(face) }
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) { [weak self] in
                guard let image = self?.avatar.view.snapshot(), let tiff = image.tiffRepresentation,
                      let png = NSBitmapImageRep(data: tiff)?.representation(using: .png, properties: [:]) else { return }
                try? png.write(to: out)
            }
        }

        watcher = SpeakingWatcher(dir: options.voiceRun) { [weak self] speech in
            self?.speech = speech
            self?.avatar.setSpeech(speech)
        }
    }

    /// A look: its colour on the same face, or its character's face built anew; the speech carries over.
    func show(look: LookKind) {
        let i = min(look.character, options.models.count - 1)
        if let avatar, i == character { avatar.apply(look); return }
        avatar?.stop()
        character = i
        let model = options.models[i]
        avatar = Avatar(model: model, rig: Rig.load(beside: model), look: look, frame: NSRect(origin: .zero, size: window.frame.size))
        // The mood file: read every 2 s (one tiny file; the voice watcher keeps to the speaking files).
        let moodFile = options.voiceRun.appendingPathComponent("avatar-mood")
        Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in
            guard let m = try? String(contentsOf: moodFile, encoding: .utf8) else { return }
            self?.avatar.setMood(m.trimmingCharacters(in: .whitespacesAndNewlines))
        }.fire()
        // The joy file: the epoch of the newest merge or release, written by bin/genius nudge.
        let joyFile = options.voiceRun.appendingPathComponent("avatar-joy")
        Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in
            guard let j = try? String(contentsOf: joyFile, encoding: .utf8),
                  let epoch = Double(j.trimmingCharacters(in: .whitespacesAndNewlines)) else { return }
            self?.avatar.setJoy(epoch)
        }.fire()
        // A double click: «later» for what the avatar reminded of last (bin/genius nudge later, 2 h aside).
        let root = options.voiceRun.deletingLastPathComponent().deletingLastPathComponent()
        avatar.view.onDoubleClick = {
            let p = Process()
            p.executableURL = root.appendingPathComponent("bin/genius")
            p.arguments = ["nudge", "later"]
            p.currentDirectoryURL = root
            try? p.run()
        }
        // A click: say what waits for you now (bin/genius nudge now → voice/bin/speak, as the avatar's session).
        avatar.view.onClick = { [weak self] in
            self?.avatar.ack()
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/bin/zsh")
            p.arguments = ["-c", "t=$(bin/genius nudge now) && [[ -n $t ]] && voice/bin/speak --from genius-avatar \"$t\""]
            p.currentDirectoryURL = root
            try? p.run()
        }
        avatar.view.onKey = { [weak self] key in
            if let n = Int(key), n >= 1, n <= LookKind.allCases.count { self?.show(look: LookKind.allCases[n - 1]) }
            if key.lowercased() == "p" { self?.togglePinned() }
        }
        avatar.view.menuItems = { [weak self] in self?.menuItems() ?? [] }
        window.contentView = avatar.view
        window.makeFirstResponder(avatar.view)
        if window.isVisible { updateSleep() }
        if speech != nil { avatar.setSpeech(speech) }
    }

    func menuItems() -> [NSMenuItem] {
        let pin = NSMenuItem(title: "Pinned to Herdr", action: #selector(togglePinned), keyEquivalent: "a")
        pin.keyEquivalentModifierMask = [.control, .option]
        pin.target = self
        pin.state = pinned ? .on : .off
        return [pin, .separator()] + LookKind.allCases.map { kind in
            let item = NSMenuItem(title: kind.title, action: #selector(pickLook(_:)), keyEquivalent: kind.key)
            item.keyEquivalentModifierMask = []
            item.target = self
            item.representedObject = kind.rawValue
            item.state = kind == avatar.look ? .on : .off
            return item
        }
    }

    @objc func togglePinned() {
        setPinned(!pinned)
        avatar.ack()
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/zsh")
        p.arguments = ["-c", "voice/bin/speak --from genius-avatar \"\(pinned ? "Прикріпилась до Херда." : "Вільна, лишаюсь тут.")\""]
        p.currentDirectoryURL = options.voiceRun.deletingLastPathComponent().deletingLastPathComponent()
        try? p.run()
    }

    /// ⌃⌥A from any app: pinned ↔ free. A Carbon hot key: no accessibility permission needed.
    var hotKey: EventHotKeyRef?
    func registerHotKey() {
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        let me = Unmanaged.passUnretained(self).toOpaque()
        InstallEventHandler(GetApplicationEventTarget(), { _, _, user in
            guard let user else { return noErr }
            let app = Unmanaged<AppDelegate>.fromOpaque(user).takeUnretainedValue()
            DispatchQueue.main.async { app.togglePinned() }
            return noErr
        }, 1, &spec, me, nil)
        let id = EventHotKeyID(signature: OSType(0x47_4E_41_56), id: 1)   // 'GNAV'
        RegisterEventHotKey(UInt32(kVK_ANSI_A), UInt32(controlKey | optionKey), id, GetApplicationEventTarget(), 0, &hotKey)
    }

    @objc func pickLook(_ item: NSMenuItem) {
        if let raw = item.representedObject as? String, let kind = LookKind(rawValue: raw) { show(look: kind) }
    }
}

extension AppDelegate {
    func applicationWillTerminate(_ note: Notification) {
        guard let url = pidFile, (try? String(contentsOf: url, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines) == "\(getpid())" else { return }
        try? FileManager.default.removeItem(at: url)
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
