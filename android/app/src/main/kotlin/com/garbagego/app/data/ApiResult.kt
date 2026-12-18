package com.garbagego.app.data

sealed interface ApiResult<out T> {
    data class Ok<T>(val value: T) : ApiResult<T>
    data class Failed(val error: ApiError) : ApiResult<Nothing>
}

sealed interface ApiError {
    /** 沒網路、網址換了或主機關了。 */
    data object Unreachable : ApiError
    data object Timeout : ApiError
    data object NotFound : ApiError
    data object RateLimited : ApiError
    data class Server(val status: Int) : ApiError

    /** 有回應，但不是約定的格式（例如網址指到別的服務）。 */
    data object BadResponse : ApiError
}
