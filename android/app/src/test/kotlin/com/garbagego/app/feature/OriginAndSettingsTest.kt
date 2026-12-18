package com.garbagego.app.feature

import com.garbagego.app.Env
import com.garbagego.app.MainDispatcherRule
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.LocationProvider
import com.garbagego.app.data.Origin
import com.garbagego.app.data.api.Health
import com.garbagego.app.feature.origin.OriginEffect
import com.garbagego.app.feature.origin.OriginIntent
import com.garbagego.app.feature.origin.OriginViewModel
import com.garbagego.app.feature.origin.PickIntent
import com.garbagego.app.feature.origin.PickOnMapViewModel
import com.garbagego.app.feature.origin.PickPlace
import com.garbagego.app.feature.settings.ConnectionCheck
import com.garbagego.app.feature.settings.SettingsIntent
import com.garbagego.app.feature.settings.SettingsViewModel
import java.io.IOException
import java.time.LocalDateTime
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class OriginAndSettingsTest {

    @get:Rule
    val main = MainDispatcherRule()

    private class FakeLocation(var granted: Boolean, var origin: Origin?) : LocationProvider {
        override fun hasPermission() = granted
        override suspend fun current() = origin
    }

    @Test
    fun `with permission the current location becomes the origin`() = runTest(main.dispatcher) {
        val env = Env(origin = null)
        val viewModel = OriginViewModel(env.session, FakeLocation(true, Origin(24.1, 120.6)))

        viewModel.onIntent(OriginIntent.UseCurrentLocation)

        assertEquals(Origin(24.1, 120.6), env.session.origin.value)
        assertEquals(OriginEffect.Navigate(Nav.Home), viewModel.effects.first())
    }

    @Test
    fun `without permission it explains first, then asks the system`() = runTest(main.dispatcher) {
        val viewModel = OriginViewModel(Env(origin = null).session, FakeLocation(false, null))

        viewModel.onIntent(OriginIntent.UseCurrentLocation)
        assertEquals(OriginEffect.Navigate(Nav.To(Route.Permission)), viewModel.effects.first())

        viewModel.onIntent(OriginIntent.AllowLocation)
        assertEquals(OriginEffect.RequestPermission, viewModel.effects.first())
    }

    @Test
    fun `denying permission leads to picking on the map`() = runTest(main.dispatcher) {
        val viewModel = OriginViewModel(Env(origin = null).session, FakeLocation(false, null))

        viewModel.onIntent(OriginIntent.PermissionResult(granted = false))

        assertEquals(OriginEffect.Navigate(Nav.To(Route.PickOnMap)), viewModel.effects.first())
    }

    @Test
    fun `no fix is explained instead of failing silently`() = runTest(main.dispatcher) {
        val env = Env(origin = null)
        val viewModel = OriginViewModel(env.session, FakeLocation(true, null))

        viewModel.onIntent(OriginIntent.UseCurrentLocation)

        assertNull(env.session.origin.value)
        assertEquals("暫時抓不到位置。請確認手機定位已開啟，或在地圖上選位置。", viewModel.state.value.message)
        assertTrue(!viewModel.state.value.locating)
    }

    @Test
    fun `picking on the map names the place under the pin and sets it as origin`() = runTest(main.dispatcher) {
        val env = Env(origin = null)
        val viewModel = PickOnMapViewModel(env.repository, env.session)

        viewModel.onIntent(PickIntent.MapMoved(Origin(24.15, 120.66)))
        advanceUntilIdle()
        assertEquals(PickPlace.Found("臺中市西區 · 示範里"), viewModel.state.value.place)

        viewModel.onIntent(PickIntent.Confirm)
        assertEquals(Origin(24.15, 120.66), env.session.origin.value)
        assertEquals(Nav.Home, viewModel.effects.first())
    }

    @Test
    fun `picking outside the service area says so`() = runTest(main.dispatcher) {
        val env = Env(origin = null)
        env.api.nearby = { _, _ -> emptyList() }
        val viewModel = PickOnMapViewModel(env.repository, env.session)
        advanceUntilIdle()

        assertEquals(PickPlace.OutOfService, viewModel.state.value.place)
    }

    @Test
    fun `settings saves a valid address and checks the connection`() = runTest(main.dispatcher) {
        val env = Env()
        val viewModel = SettingsViewModel(env.repository, env.settings, isDebug = true)
        assertEquals("http://10.0.2.2:8000", viewModel.state.value.url)

        viewModel.onIntent(SettingsIntent.UrlChanged("https://api.example.com"))
        viewModel.onIntent(SettingsIntent.SimulatedAtChanged("2026-11-23 18:49"))
        viewModel.onIntent(SettingsIntent.Apply)

        assertEquals("https://api.example.com/", env.settings.value.value.baseUrl)
        assertEquals(LocalDateTime.of(2026, 11, 23, 18, 49), env.settings.value.value.simulatedAt)
        assertEquals(ConnectionCheck.Connected("11 月 23 日 週一 18:48"), viewModel.state.value.applied!!.check)
    }

    @Test
    fun `settings refuses an unusable address or time without saving`() = runTest(main.dispatcher) {
        val env = Env()
        val before = env.settings.value.value
        val viewModel = SettingsViewModel(env.repository, env.settings, isDebug = true)

        viewModel.onIntent(SettingsIntent.UrlChanged("http://api.example.com"))
        viewModel.onIntent(SettingsIntent.Apply)
        assertNotNull(viewModel.state.value.error)

        viewModel.onIntent(SettingsIntent.UrlChanged("https://api.example.com"))
        assertNull(viewModel.state.value.error)
        viewModel.onIntent(SettingsIntent.SimulatedAtChanged("明天"))
        viewModel.onIntent(SettingsIntent.Apply)
        assertNotNull(viewModel.state.value.error)

        assertEquals(before, env.settings.value.value)
        assertNull(viewModel.state.value.applied)
    }

    @Test
    fun `settings reports a server that cannot be reached or has no database`() = runTest(main.dispatcher) {
        val env = Env()
        env.api.health = { throw IOException() }
        val viewModel = SettingsViewModel(env.repository, env.settings, isDebug = true)
        viewModel.onIntent(SettingsIntent.Apply)
        assertEquals(ConnectionCheck.Failed(ApiError.Unreachable), viewModel.state.value.applied!!.check)

        env.api.health = { Health("error") }
        viewModel.onIntent(SettingsIntent.Apply)
        assertEquals(ConnectionCheck.DatabaseDown, viewModel.state.value.applied!!.check)
    }
}
