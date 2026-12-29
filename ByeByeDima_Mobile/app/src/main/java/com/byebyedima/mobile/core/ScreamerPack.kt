package com.byebyedima.mobile.core

import androidx.annotation.DrawableRes
import com.byebyedima.mobile.R

/** Screamer pack shared with the PC: 12 generated + 12 downloaded (CC0/PD) variants. */
object ScreamerPack {
    val items: List<ScreamerInfo> = listOf(
        ScreamerInfo("red_eyes", "Красные глаза", 3.4, "generated"),
        ScreamerInfo("grin", "Улыбка", 3.6, "generated"),
        ScreamerInfo("skull", "Череп", 3.2, "generated"),
        ScreamerInfo("ghost", "Призрак", 3.8, "generated"),
        ScreamerInfo("doll", "Кукла", 3.5, "generated"),
        ScreamerInfo("clown", "Клоун", 3.3, "generated"),
        ScreamerInfo("static", "Помехи", 2.9, "generated"),
        ScreamerInfo("maw", "Пасть", 3.7, "generated"),
        ScreamerInfo("shadow", "Тень", 4.0, "generated"),
        ScreamerInfo("glitch", "Глитч", 2.8, "generated"),
        ScreamerInfo("banshee", "Банши", 4.1, "generated"),
        ScreamerInfo("abyss", "Бездна", 3.9, "generated"),
        ScreamerInfo("net_orlok", "Носферату", 3.9, "internet"),
        ScreamerInfo("net_phantom", "Призрак оперы", 3.8, "internet"),
        ScreamerInfo("net_caligari", "Чезаре", 3.8, "internet"),
        ScreamerInfo("net_haxan", "Ведьма", 3.9, "internet"),
        ScreamerInfo("net_scream", "Крик", 4.0, "internet"),
        ScreamerInfo("net_ghost_photo", "Призрак на фото", 3.4, "internet"),
        ScreamerInfo("net_goya", "Сон разума", 3.8, "internet"),
        ScreamerInfo("net_nightmare", "Кошмар", 4.2, "internet"),
        ScreamerInfo("net_demon", "Демон", 4.0, "internet"),
        ScreamerInfo("net_skull", "Проклятый череп", 3.9, "internet"),
        ScreamerInfo("net_clown", "Клоун с сигарой", 4.1, "internet"),
        ScreamerInfo("net_zombies", "Мертвецы", 4.0, "internet"),
    )

    @DrawableRes
    fun res(id: String?): Int = when (id) {
        "red_eyes" -> R.drawable.screamer_red_eyes
        "grin" -> R.drawable.screamer_grin
        "skull" -> R.drawable.screamer_skull
        "ghost" -> R.drawable.screamer_ghost
        "doll" -> R.drawable.screamer_doll
        "clown" -> R.drawable.screamer_clown
        "static" -> R.drawable.screamer_static
        "maw" -> R.drawable.screamer_maw
        "shadow" -> R.drawable.screamer_shadow
        "glitch" -> R.drawable.screamer_glitch
        "banshee" -> R.drawable.screamer_banshee
        "abyss" -> R.drawable.screamer_abyss
        "net_orlok" -> R.drawable.screamer_net_orlok
        "net_phantom" -> R.drawable.screamer_net_phantom
        "net_caligari" -> R.drawable.screamer_net_caligari
        "net_haxan" -> R.drawable.screamer_net_haxan
        "net_scream" -> R.drawable.screamer_net_scream
        "net_ghost_photo" -> R.drawable.screamer_net_ghost_photo
        "net_goya" -> R.drawable.screamer_net_goya
        "net_nightmare" -> R.drawable.screamer_net_nightmare
        "net_demon" -> R.drawable.screamer_net_demon
        "net_skull" -> R.drawable.screamer_net_skull
        "net_clown" -> R.drawable.screamer_net_clown
        "net_zombies" -> R.drawable.screamer_net_zombies
        else -> R.drawable.screamer_red_eyes
    }
}
