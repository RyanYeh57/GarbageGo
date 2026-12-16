package com.garbagego.app.data

import java.time.LocalDateTime
import kotlinx.coroutines.flow.MutableStateFlow

class FakeSettingsStore(initial: Settings = Settings("http://10.0.2.2:8000/", null)) : SettingsStore {
    val value = MutableStateFlow(initial)
    override val settings = value

    override suspend fun save(baseUrl: String, simulatedAt: LocalDateTime?) {
        value.value = Settings(baseUrl, simulatedAt)
    }
}
