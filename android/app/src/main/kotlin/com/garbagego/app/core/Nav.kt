package com.garbagego.app.core

import kotlinx.serialization.Serializable

sealed interface Route {
    @Serializable data object Home : Route
    @Serializable data object Nearby : Route
    @Serializable data object Chat : Route
    @Serializable data class Walk(val stopId: Long) : Route
    @Serializable data class StopDetail(val stopId: Long) : Route
    @Serializable data object DataInfo : Route
    @Serializable data object Origin : Route
    @Serializable data object Permission : Route
    @Serializable data object PickOnMap : Route
    @Serializable data object Settings : Route
}

/** 底部導覽的三個分頁。 */
enum class Tab(val route: Route) { Recommend(Route.Home), Map(Route.Nearby), Chat(Route.Chat) }

/** ViewModel 發出的導頁 Effect，由 NavHost 執行。 */
sealed interface Nav {
    data class To(val route: Route) : Nav
    data class SwitchTab(val tab: Tab) : Nav
    data object Back : Nav

    /** 回到推薦主畫面，清掉中間的頁面。 */
    data object Home : Nav
}
