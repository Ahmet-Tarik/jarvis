// Standalone runner for the screen-geometry self-test, so it can run without rebuilding JARVIS.app
// (a rebuild resets the app's macOS permissions). Built and run by app/tests/run.sh.
import AppKit
exit(GeometrySelfTest.runAll())
