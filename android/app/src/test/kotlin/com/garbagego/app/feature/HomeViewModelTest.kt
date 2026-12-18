package com.garbagego.app.feature

import com.garbagego.app.Env
import com.garbagego.app.MainDispatcherRule
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.core.Tab
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.Origin
import com.garbagego.app.feature.home.HomeContent
import com.garbagego.app.feature.home.HomeIntent
import com.garbagego.app.feature.home.HomeViewModel
import com.garbagego.app.httpError
import com.garbagego.app.recommendation
import java.io.IOException
import java.time.Instant
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withTimeoutOrNull
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class HomeViewModelTest {

    @get:Rule
    val main = MainDispatcherRule()
    private var now = Instant.parse("2026-11-23T10:49:00Z")

    private fun viewModel(env: Env) = HomeViewModel(env.repository, env.session, env.settings) { now }

    @Test
    fun `shows the recommendation, the district and how many stops are within 500 m`() = runTest(main.dispatcher) {
        val env = Env()

        val state = viewModel(env).state.value

        val content = state.content as HomeContent.Recommended
        assertEquals(1L, content.primary.stop.id)
        assertEquals(listOf(3L), content.alternatives.map { it.stop.id })
        assertEquals(3, content.nearbyCount)
        assertEquals("西區", state.area)
        assertEquals(1L, env.session.recommendation.value!!.primary!!.stop.id)
    }

    @Test
    fun `without an origin it asks for one`() = runTest(main.dispatcher) {
        val viewModel = viewModel(Env(origin = null))

        assertEquals(HomeContent.NeedsOrigin, viewModel.state.value.content)
        assertEquals(Nav.To(Route.Origin), viewModel.effects.first())
    }

    @Test
    fun `it asks for an origin only once, so a late request cannot pull the user back`() = runTest(main.dispatcher) {
        val env = Env(origin = null)
        val viewModel = viewModel(env)
        assertEquals(Nav.To(Route.Origin), viewModel.effects.first())

        env.settings.save("https://api.example.com/", null)
        env.session.setOrigin(Origin(24.1, 120.6))

        assertNull(withTimeoutOrNull(1_000) { viewModel.effects.first() })
    }

    @Test
    fun `retrying after a failure shows loading instead of the old error`() = runTest(main.dispatcher) {
        val env = Env()
        env.api.recommend = { throw IOException() }
        val viewModel = viewModel(env)
        val gate = CompletableDeferred<Unit>()
        env.api.recommend = { gate.await(); recommendation() }

        viewModel.onIntent(HomeIntent.Refresh)

        assertEquals(HomeContent.Loading, viewModel.state.value.content)
        gate.complete(Unit)
    }

    @Test
    fun `nothing reachable shows the backend message`() = runTest(main.dispatcher) {
        val env = Env()
        env.api.recommend = { recommendation(primary = null, alternatives = emptyList(), message = "附近沒有來得及的點。") }

        assertEquals(HomeContent.Nothing("附近沒有來得及的點。"), viewModel(env).state.value.content)
    }

    @Test
    fun `outside the service area is said plainly`() = runTest(main.dispatcher) {
        val env = Env()
        env.api.nearby = { _, _ -> emptyList() }
        env.api.recommend = { recommendation(primary = null, alternatives = emptyList(), message = "附近沒有來得及的點。") }

        val state = viewModel(env).state.value

        assertEquals("不在服務範圍", state.area)
        assertTrue((state.content as HomeContent.Nothing).message.contains("2 公里內沒有收運點"))
    }

    @Test
    fun `failure can be retried`() = runTest(main.dispatcher) {
        val env = Env()
        env.api.recommend = { throw IOException() }
        val viewModel = viewModel(env)
        assertEquals(HomeContent.Failed(ApiError.Unreachable), viewModel.state.value.content)
        assertNull(env.session.recommendation.value)

        env.api.recommend = { recommendation() }
        viewModel.onIntent(HomeIntent.Refresh)

        assertTrue(viewModel.state.value.content is HomeContent.Recommended)
    }

    @Test
    fun `a failed district lookup does not hide the recommendation`() = runTest(main.dispatcher) {
        val env = Env()
        env.api.nearby = { _, _ -> throw httpError(500) }

        val state = viewModel(env).state.value

        assertEquals("西區", state.area)
        assertNull((state.content as HomeContent.Recommended).nearbyCount)
    }

    @Test
    fun `refresh keeps the old result on screen until the new one arrives`() = runTest(main.dispatcher) {
        val env = Env()
        val viewModel = viewModel(env)
        val gate = CompletableDeferred<Unit>()
        env.api.recommend = { gate.await(); recommendation() }

        viewModel.onIntent(HomeIntent.Refresh)

        assertTrue(viewModel.state.value.refreshing)
        assertTrue(viewModel.state.value.content is HomeContent.Recommended)
        gate.complete(Unit)
        assertTrue(!viewModel.state.value.refreshing)
    }

    @Test
    fun `a new origin reloads`() = runTest(main.dispatcher) {
        val env = Env()
        viewModel(env)

        env.session.setOrigin(Origin(24.2, 120.6))

        assertEquals(2, env.api.recommendCalls)
    }

    @Test
    fun `coming back reloads only when the result is over a minute old`() = runTest(main.dispatcher) {
        val env = Env()
        val viewModel = viewModel(env)

        viewModel.onIntent(HomeIntent.Resumed)
        assertEquals(1, env.api.recommendCalls)

        now = now.plusSeconds(61)
        viewModel.onIntent(HomeIntent.Resumed)
        assertEquals(2, env.api.recommendCalls)
    }

    @Test
    fun `navigation goes through effects`() = runTest(main.dispatcher) {
        val viewModel = viewModel(Env())

        viewModel.onIntent(HomeIntent.OpenWalk(1))
        assertEquals(Nav.To(Route.Walk(1)), viewModel.effects.first())
        viewModel.onIntent(HomeIntent.OpenStop(3))
        assertEquals(Nav.To(Route.StopDetail(3)), viewModel.effects.first())
        viewModel.onIntent(HomeIntent.SelectTab(Tab.Chat))
        assertEquals(Nav.SwitchTab(Tab.Chat), viewModel.effects.first())
    }
}
