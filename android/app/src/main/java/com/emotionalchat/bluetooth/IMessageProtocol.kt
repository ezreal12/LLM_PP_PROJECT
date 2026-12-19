package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage

/**
 * 메시지 직렬화/역직렬화 인터페이스.
 * Bluetooth 팀은 이 인터페이스의 구현체를 사용한다.
 */
interface IMessageProtocol {
    /** 발신 메시지 객체를 JSON 문자열로 직렬화 */
    fun serialize(message: OutgoingMessage): String

    /** 수신된 JSON 문자열을 메시지 객체로 역직렬화 */
    fun deserialize(json: String): IncomingMessage
}
