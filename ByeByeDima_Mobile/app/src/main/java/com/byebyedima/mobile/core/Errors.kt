package com.byebyedima.mobile.core

/** Error returned by the PC API or transport. */
class ApiException(
    val code: String,
    override val message: String,
    val httpStatus: Int = 0,
) : Exception(message)

/** Error raised by the mobile update pipeline. */
class UpdateException(
    val code: String,
    override val message: String,
) : Exception(message)
