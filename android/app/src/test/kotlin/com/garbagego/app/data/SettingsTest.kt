package com.garbagego.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SettingsTest {

    @Test
    fun `normalizes a usable address`() {
        assertEquals("https://api.example.com/", normalizeBaseUrl(" https://api.example.com ", allowHttp = false))
        assertEquals("https://api.example.com/v1/", normalizeBaseUrl("https://api.example.com/v1", allowHttp = false))
        assertEquals("http://10.0.2.2:8000/", normalizeBaseUrl("http://10.0.2.2:8000", allowHttp = true))
    }

    @Test
    fun `rejects what retrofit cannot use`() {
        assertNull(normalizeBaseUrl("", allowHttp = true))
        assertNull(normalizeBaseUrl("api.example.com", allowHttp = true))
        assertNull(normalizeBaseUrl("ftp://api.example.com", allowHttp = true))
    }

    @Test
    fun `http is limited to this machine and to debug builds`() {
        assertNull(normalizeBaseUrl("http://10.0.2.2:8000", allowHttp = false))
        assertNull(normalizeBaseUrl("http://api.example.com", allowHttp = true))
    }
}
