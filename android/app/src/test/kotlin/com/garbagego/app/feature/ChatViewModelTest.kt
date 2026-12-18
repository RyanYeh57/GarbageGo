package com.garbagego.app.feature

import com.garbagego.app.Env
import com.garbagego.app.MainDispatcherRule
import com.garbagego.app.at
import com.garbagego.app.core.Nav
import com.garbagego.app.core.Route
import com.garbagego.app.core.Tab
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.api.ChatResponse
import com.garbagego.app.data.api.ChatToolName
import com.garbagego.app.data.api.ChatToolResult
import com.garbagego.app.feature.chat.Answer
import com.garbagego.app.feature.chat.ChatIntent
import com.garbagego.app.feature.chat.ChatStage
import com.garbagego.app.feature.chat.ChatViewModel
import com.garbagego.app.httpError
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test

class ChatViewModelTest {

    @get:Rule
    val main = MainDispatcherRule()

    private val recommendJson = """{"at": "2026-11-23T18:49:00+08:00", "alternatives": [], "primary": {
        "stop": {"id": 1, "area": "西區", "village": "示範里", "address": "臺中市西區示範路1號", "lat": 24.1, "lon": 120.6,
          "geocode_level": "exact", "today_slots": [], "distance_m": 75},
        "walk": {"duration_s": 120, "distance_m": 75, "method": "valhalla"},
        "eta": {"status": "live", "eta_low": "2026-11-23T19:01:00+08:00", "eta_high": "2026-11-23T19:08:00+08:00"},
        "feasible": true, "risks": [], "reason": "走路 2 分鐘。"}}"""

    private fun viewModel(env: Env) = ChatViewModel(env.repository, env.session)

    @Test
    fun `opens on the entry with the place being asked about`() = runTest(main.dispatcher) {
        val state = viewModel(Env()).state.value

        assertEquals(ChatStage.Entry, state.stage)
        assertEquals("臺中市西區 · 示範里", state.place)
    }

    @Test
    fun `an answer backed by a recommendation links to the stop`() = runTest(main.dispatcher) {
        val env = Env()
        env.api.chat = {
            ChatResponse(
                "先去示範路1號。",
                listOf(ChatToolResult(ChatToolName.RecommendStops, Json.parseToJsonElement(recommendJson))),
                at("18:49"),
            )
        }
        val viewModel = viewModel(env)

        viewModel.onIntent(ChatIntent.Send("現在去哪倒？"))

        val answer = viewModel.state.value.answer as Answer.Ready
        assertEquals(ChatStage.Answer, viewModel.state.value.stage)
        assertEquals("現在去哪倒？", viewModel.state.value.question)
        assertEquals("先去示範路 1 號", answer.title)
        assertEquals("先去示範路1號。", answer.reply)
        assertEquals("附近收運點、步行估計、預估到點時間", answer.basis)
        assertEquals(1L, answer.stopId)

        viewModel.onIntent(ChatIntent.OpenStop(1))
        assertEquals(Nav.To(Route.StopDetail(1)), viewModel.effects.first())
    }

    @Test
    fun `an answer that looked nothing up has no basis`() = runTest(main.dispatcher) {
        val viewModel = viewModel(Env())

        viewModel.onIntent(ChatIntent.Send("你好"))

        val answer = viewModel.state.value.answer as Answer.Ready
        assertNull(answer.title)
        assertNull(answer.basis)
        assertNull(answer.stopId)
    }

    @Test
    fun `failures are kept as an answer and never retried automatically`() = runTest(main.dispatcher) {
        val env = Env()
        env.api.chat = { throw httpError(503) }
        val viewModel = viewModel(env)

        viewModel.onIntent(ChatIntent.Send("現在去哪倒？"))

        assertEquals(Answer.Failed(ApiError.Server(503)), viewModel.state.value.answer)
        assertEquals(1, env.api.questions.size)
        viewModel.onIntent(ChatIntent.SelectTab(Tab.Recommend))
        assertEquals(Nav.SwitchTab(Tab.Recommend), viewModel.effects.first())
    }

    @Test
    fun `blank questions are not sent and drafts stop at 500 characters`() = runTest(main.dispatcher) {
        val env = Env()
        val viewModel = viewModel(env)

        viewModel.onIntent(ChatIntent.OpenDraft)
        viewModel.onIntent(ChatIntent.DraftChanged("  "))
        viewModel.onIntent(ChatIntent.SendDraft)
        assertEquals(ChatStage.Draft, viewModel.state.value.stage)
        assertEquals(emptyList<String>(), env.api.questions)

        viewModel.onIntent(ChatIntent.DraftChanged("問".repeat(600)))
        assertEquals(500, viewModel.state.value.draft.length)
        viewModel.onIntent(ChatIntent.SendDraft)
        assertEquals(500, env.api.questions.single().length)
        assertEquals("", viewModel.state.value.draft)
    }

    @Test
    fun `only one question is in flight at a time`() = runTest(main.dispatcher) {
        val env = Env()
        val gate = CompletableDeferred<Unit>()
        env.api.chat = { gate.await(); ChatResponse("好的。", emptyList(), at("18:50")) }
        val viewModel = viewModel(env)

        viewModel.onIntent(ChatIntent.Send("第一題"))
        assertEquals(Answer.Thinking, viewModel.state.value.answer)
        viewModel.onIntent(ChatIntent.Send("第二題"))
        gate.complete(Unit)

        assertEquals(listOf("第一題"), env.api.questions)
    }

    @Test
    fun `back walks out of the draft and the answer before leaving`() = runTest(main.dispatcher) {
        val viewModel = viewModel(Env())
        viewModel.onIntent(ChatIntent.Send("第一題"))
        viewModel.onIntent(ChatIntent.OpenDraft)

        viewModel.onIntent(ChatIntent.Back)
        assertEquals(ChatStage.Answer, viewModel.state.value.stage)
        viewModel.onIntent(ChatIntent.Back)
        assertEquals(ChatStage.Entry, viewModel.state.value.stage)
        viewModel.onIntent(ChatIntent.Back)
        assertEquals(Nav.Back, viewModel.effects.first())
    }

    @Test
    fun `without an origin it asks for one before sending`() = runTest(main.dispatcher) {
        val env = Env(origin = null)
        val viewModel = viewModel(env)

        viewModel.onIntent(ChatIntent.Send("現在去哪倒？"))

        assertEquals(Nav.To(Route.Origin), viewModel.effects.first())
        assertEquals(emptyList<String>(), env.api.questions)
    }
}
