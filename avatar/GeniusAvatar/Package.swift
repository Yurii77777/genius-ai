// swift-tools-version:5.9
// GeniusAvatar — the agent avatar in its own native macOS window (Swift, AppKit, SceneKit on Metal).
// GLTFKit2 (MIT, github.com/warrenm/GLTFKit2) loads the GLB with its morph targets: Apple's own
// glTF import (usdcat) drops every morph target, so a GLB has no clean path to USDZ here.
import PackageDescription

let package = Package(
    name: "GeniusAvatar",
    platforms: [.macOS(.v14)],
    dependencies: [
        .package(url: "https://github.com/warrenm/GLTFKit2.git", exact: "0.5.15"),
    ],
    targets: [
        .executableTarget(
            name: "GeniusAvatar",
            dependencies: [.product(name: "GLTFKit2", package: "GLTFKit2")]
        ),
    ]
)
