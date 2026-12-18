package com.garbagego.app

import android.content.Context
import androidx.datastore.preferences.preferencesDataStore
import com.garbagego.app.data.DataStoreSettingsStore
import com.garbagego.app.data.GarbageGoRepository
import com.garbagego.app.data.LocationProvider
import com.garbagego.app.data.SessionStore
import com.garbagego.app.data.SettingsStore
import com.garbagego.app.data.SystemLocationProvider
import com.garbagego.app.data.api.createGarbageGoApi
import com.garbagego.app.data.api.createHttpClient

private val Context.settingsDataStore by preferencesDataStore("settings")

/** 手動 DI：整個 App 共用一份。 */
class AppContainer(context: Context) {
    private val httpClient = createHttpClient()
    val settings: SettingsStore = DataStoreSettingsStore(context.settingsDataStore, BuildConfig.DEFAULT_BASE_URL)
    val session = SessionStore()
    val location: LocationProvider = SystemLocationProvider(context)
    val repository = GarbageGoRepository(settings, { createGarbageGoApi(it, httpClient) })
}
