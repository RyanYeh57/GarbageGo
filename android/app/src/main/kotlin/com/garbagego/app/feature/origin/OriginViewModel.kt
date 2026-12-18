package com.garbagego.app.feature.origin

import androidx.lifecycle.viewModelScope
import com.garbagego.app.core.MviViewModel
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.data.LocationProvider
import com.garbagego.app.data.SessionStore
import kotlinx.coroutines.launch

data class OriginState(val locating: Boolean = false, val message: String? = null)

sealed interface OriginIntent {
    data object UseCurrentLocation : OriginIntent
    data object AllowLocation : OriginIntent
    data class PermissionResult(val granted: Boolean) : OriginIntent
    data object PickOnMap : OriginIntent
    data object OpenSettings : OriginIntent
    data object Back : OriginIntent
}

sealed interface OriginEffect {
    data class Navigate(val nav: Nav) : OriginEffect
    data object RequestPermission : OriginEffect
}

/** 「出發位置」和「定位授權」兩個畫面共用：都是為了拿到出發位置。 */
class OriginViewModel(
    private val session: SessionStore,
    private val location: LocationProvider,
) : MviViewModel<OriginState, OriginIntent, OriginEffect>(OriginState()) {

    override fun onIntent(intent: OriginIntent) {
        when (intent) {
            OriginIntent.UseCurrentLocation ->
                if (location.hasPermission()) locate() else navigate(Nav.To(Route.Permission))

            OriginIntent.AllowLocation ->
                if (location.hasPermission()) locate() else emit(OriginEffect.RequestPermission)

            is OriginIntent.PermissionResult -> if (intent.granted) locate() else navigate(Nav.To(Route.PickOnMap))
            OriginIntent.PickOnMap -> navigate(Nav.To(Route.PickOnMap))
            OriginIntent.OpenSettings -> navigate(Nav.To(Route.Settings))
            OriginIntent.Back -> navigate(Nav.Back)
        }
    }

    private fun navigate(nav: Nav) = emit(OriginEffect.Navigate(nav))

    private fun locate() {
        if (state.value.locating) return
        reduce { OriginState(locating = true) }
        viewModelScope.launch {
            val origin = location.current()
            if (origin == null) {
                reduce { OriginState(message = "暫時抓不到位置。請確認手機定位已開啟，或在地圖上選位置。") }
            } else {
                session.setOrigin(origin)
                reduce { OriginState() }
                navigate(Nav.Home)
            }
        }
    }
}
