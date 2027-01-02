import SwiftUI

/// The bar at the bottom. An open chat hides it, as its message box takes that place.
struct Tabs: View {
    @Environment(AppModel.self) private var app

    var body: some View {
        TabView(selection: Binding { app.place } set: { app.press($0) }) {
            if let api = app.api {
                DashboardScreen(api: api).id(api.server)  // another server starts afresh
                    .tabItem { Label("Dashboard", systemImage: "chart.pie") }.tag(Place.dashboard)
            }
            ChatList()
                .tabItem { Label("Chats", systemImage: "bubble.left.and.bubble.right") }.tag(Place.chats)
        }
    }
}
