import SwiftUI

@main
struct DietTrackerApp: App {
    @State private var app = AppModel()

    var body: some Scene {
        WindowGroup { RootView().environment(app) }
    }
}
