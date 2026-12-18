package com.garbagego.app.feature

import com.garbagego.app.Env
import com.garbagego.app.MainDispatcherRule
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.core.Tab
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.Origin
import com.garbagego.app.data.api.EtaEstimate
import com.garbagego.app.data.api.EtaStatus
import com.garbagego.app.data.api.WalkMethod
import com.garbagego.app.feature.nearby.NearbyContent
import com.garbagego.app.feature.nearby.NearbyIntent
import com.garbagego.app.feature.nearby.NearbyViewModel
import com.garbagego.app.feature.stop.StopContent
import com.garbagego.app.feature.stop.StopIntent
import com.garbagego.app.feature.stop.StopRole
import com.garbagego.app.feature.stop.StopViewModel
import com.garbagego.app.feature.walk.WalkContent
import com.garbagego.app.feature.walk.WalkIntent
import com.garbagego.app.feature.walk.WalkViewModel
import com.garbagego.app.httpError
import com.garbagego.app.recommendation
import com.garbagego.app.walkRoute
import java.io.IOException
import java.time.LocalDateTime
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class StopViewModelsTest {

    @get:Rule
    val main = MainDispatcherRule()

    // 2026-11-23 是星期一，stopDetail 只有星期一有班。
    private val monday = LocalDateTime.of(2026, 11, 23, 18, 49)
    private fun env() = Env().apply { settings.value.value = settings.value.value.copy(simulatedAt = monday) }

    @Test
    fun `nearby lists stops within 500 m and fills in walking time from the recommendation`() = runTest(main.dispatcher) {
        val env = env().apply { session.recommendation.value = recommendation() }

        val state = NearbyViewModel(env.repository, env.session).state.value

        val stops = (state.content as NearbyContent.Ready).stops
        assertEquals(listOf("01", "02", "03"), stops.map { it.number })
        assertEquals(
            listOf("推薦 · 步行約 2 分鐘", "表定 19:00–19:10 · 直線 180 m", "備選 · 步行約 4 分鐘"),
            stops.map { it.meta },
        )
        assertEquals(listOf(StopRole.Primary, StopRole.Other, StopRole.Alternative), stops.map { it.role })
        assertEquals("西區", state.area)
    }

    @Test
    fun `nearby distinguishes no stops close by from out of service area`() = runTest(main.dispatcher) {
        val env = env()
        env.api.nearby = { _, _ -> listOf(com.garbagego.app.stop(4, 900)) }
        assertEquals(emptyList<Any>(), (NearbyViewModel(env.repository, env.session).state.value.content as NearbyContent.Ready).stops)

        env.api.nearby = { _, _ -> emptyList() }
        assertEquals(NearbyContent.OutOfService, NearbyViewModel(env.repository, env.session).state.value.content)
    }

    @Test
    fun `nearby retries and navigates`() = runTest(main.dispatcher) {
        val env = env()
        env.api.nearby = { _, _ -> throw IOException() }
        val viewModel = NearbyViewModel(env.repository, env.session)
        assertEquals(NearbyContent.Failed(ApiError.Unreachable), viewModel.state.value.content)

        env.api.nearby = { _, _ -> listOf(com.garbagego.app.stop(1)) }
        viewModel.onIntent(NearbyIntent.Retry)
        assertEquals(1, (viewModel.state.value.content as NearbyContent.Ready).stops.size)

        viewModel.onIntent(NearbyIntent.OpenStop(1))
        assertEquals(Nav.To(Route.StopDetail(1)), viewModel.effects.first())
    }

    @Test
    fun `stop detail shows the estimate, today and the week`() = runTest(main.dispatcher) {
        val env = env().apply { session.recommendation.value = recommendation() }

        val content = StopViewModel(1, env.repository, env.session, env.settings).state.value as StopContent.Ready

        assertEquals("GPS 估計", content.eta.badge)
        assertEquals(StopRole.Primary, content.role)
        assertEquals("19:00–19:10 · 一般垃圾", content.today)
        assertEquals("週一", content.weekly.rows.first().days)
    }

    @Test
    fun `stop detail offers walking only while the truck can still come`() = runTest(main.dispatcher) {
        val env = env()
        fun canWalk(status: EtaStatus): Boolean {
            env.api.eta = { EtaEstimate(status) }
            return (StopViewModel(9, env.repository, env.session, env.settings).state.value as StopContent.Ready).canWalk
        }

        for (status in listOf(EtaStatus.Live, EtaStatus.ScheduleOnly, EtaStatus.Historical, EtaStatus.Stale)) {
            assertTrue("$status", canWalk(status))
        }
        for (status in listOf(EtaStatus.Passed, EtaStatus.MaybePassed, EtaStatus.NoData, EtaStatus.Unknown)) {
            assertTrue("$status", !canWalk(status))
        }
    }

    @Test
    fun `no collection today hides the timetable line`() = runTest(main.dispatcher) {
        val env = env()
        env.api.eta = { EtaEstimate(EtaStatus.NoData) }

        assertNull((StopViewModel(1, env.repository, env.session, env.settings).state.value as StopContent.Ready).today)
    }

    @Test
    fun `missing stop is reported as not found`() = runTest(main.dispatcher) {
        val env = env()
        env.api.stop = { throw httpError(404) }
        val viewModel = StopViewModel(999, env.repository, env.session, env.settings)

        assertEquals(StopContent.Failed(ApiError.NotFound), viewModel.state.value)
        viewModel.onIntent(StopIntent.OpenNearby)
        assertEquals(Nav.SwitchTab(Tab.Map), viewModel.effects.first())
    }

    @Test
    fun `walk shows the route with longitude first converted`() = runTest(main.dispatcher) {
        val env = env().apply { session.recommendation.value = recommendation() }

        val content = WalkViewModel(3, env.repository, env.session).state.value as WalkContent.Ready

        assertEquals(StopRole.Alternative, content.role)
        assertEquals(2, content.minutes)
        assertEquals("75 m", content.distance)
        assertEquals(Origin(24.148, 120.674), content.path?.first())
    }

    @Test
    fun `walk without a street network draws no path`() = runTest(main.dispatcher) {
        val env = env()
        env.api.walk = { walkRoute.copy(method = WalkMethod.Fallback, durationS = 300) }

        val content = WalkViewModel(1, env.repository, env.session).state.value as WalkContent.Ready

        assertNull(content.path)
        assertEquals(5, content.minutes)
    }

    @Test
    fun `walk failures are shown and retried`() = runTest(main.dispatcher) {
        val env = env()
        env.api.walk = { throw httpError(500) }
        val viewModel = WalkViewModel(1, env.repository, env.session)
        assertEquals(WalkContent.Failed(ApiError.Server(500)), viewModel.state.value)

        env.api.walk = { walkRoute }
        viewModel.onIntent(WalkIntent.Retry)
        assertTrue(viewModel.state.value is WalkContent.Ready)
    }

    @Test
    fun `walk without an origin asks for one`() = runTest(main.dispatcher) {
        val env = Env(origin = null)

        assertEquals(WalkContent.NeedsOrigin, WalkViewModel(1, env.repository, env.session).state.value)
    }
}
