package com.garbagego.app.navigation

import androidx.compose.runtime.Composable
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import com.garbagego.app.AppContainer
import com.garbagego.app.BuildConfig
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.core.Tab
import com.garbagego.app.feature.chat.ChatRoute
import com.garbagego.app.feature.chat.ChatViewModel
import com.garbagego.app.feature.datainfo.DataInfoScreen
import com.garbagego.app.feature.home.HomeRoute
import com.garbagego.app.feature.home.HomeViewModel
import com.garbagego.app.feature.nearby.NearbyRoute
import com.garbagego.app.feature.nearby.NearbyViewModel
import com.garbagego.app.feature.origin.OriginRoute
import com.garbagego.app.feature.origin.OriginViewModel
import com.garbagego.app.feature.origin.PermissionRoute
import com.garbagego.app.feature.origin.PickOnMapRoute
import com.garbagego.app.feature.origin.PickOnMapViewModel
import com.garbagego.app.feature.settings.SettingsRoute
import com.garbagego.app.feature.settings.SettingsViewModel
import com.garbagego.app.feature.stop.StopRoute
import com.garbagego.app.feature.stop.StopViewModel
import com.garbagego.app.feature.walk.WalkRoute
import com.garbagego.app.feature.walk.WalkViewModel

@Composable
fun GarbageGoNavHost(container: AppContainer) {
    val controller = rememberNavController()
    val navigate: (Nav) -> Unit = controller::perform
    with(container) {
        NavHost(controller, startDestination = Route.Home) {
            composable<Route.Home> { HomeRoute(viewModel { HomeViewModel(repository, session, settings) }, navigate) }
            composable<Route.Nearby> { NearbyRoute(viewModel { NearbyViewModel(repository, session) }, navigate) }
            composable<Route.Chat> { ChatRoute(viewModel { ChatViewModel(repository, session) }, navigate) }
            composable<Route.Walk> { entry ->
                val stopId = entry.toRoute<Route.Walk>().stopId
                WalkRoute(viewModel { WalkViewModel(stopId, repository, session) }, navigate)
            }
            composable<Route.StopDetail> { entry ->
                val stopId = entry.toRoute<Route.StopDetail>().stopId
                StopRoute(viewModel { StopViewModel(stopId, repository, session, settings) }, navigate)
            }
            composable<Route.DataInfo> { DataInfoScreen(onBack = { navigate(Nav.Back) }) }
            composable<Route.Origin> { OriginRoute(viewModel { OriginViewModel(session, location) }, navigate) }
            composable<Route.Permission> { PermissionRoute(viewModel { OriginViewModel(session, location) }, navigate) }
            composable<Route.PickOnMap> { PickOnMapRoute(viewModel { PickOnMapViewModel(repository, session) }, navigate) }
            composable<Route.Settings> {
                SettingsRoute(viewModel { SettingsViewModel(repository, settings, BuildConfig.DEBUG) }, navigate)
            }
        }
    }
}

private fun NavController.perform(nav: Nav) {
    when (nav) {
        // 已經在返回堆疊裡就退回去：步行和詳情互相連結，不退會越疊越多。
        is Nav.To -> if (!popBackStack(nav.route, inclusive = false)) {
            navigate(nav.route) { launchSingleTop = true }
        }

        is Nav.SwitchTab -> if (nav.tab == Tab.Recommend) {
            popBackStack(Route.Home, inclusive = false)
        } else {
            navigate(nav.tab.route) {
                popUpTo(Route.Home)
                launchSingleTop = true
            }
        }

        Nav.Back -> popBackStack()
        Nav.Home -> popBackStack(Route.Home, inclusive = false)
    }
}
