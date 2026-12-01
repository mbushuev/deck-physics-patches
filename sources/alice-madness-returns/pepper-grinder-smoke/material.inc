/* Edits to the two SHA-1-matched SM3 shaders. Copy ranges address DWORDs in
   the game-supplied program. Literal words encode the changed instructions. */
static void make_compact(const DWORD *game, DWORD *out)
{
    {
        static const DWORD words[] = {
            0xffff0300u,
        };
        memcpy(out + 0, words, sizeof(words));
    }
    memcpy(out + 1, game + 152, 88 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x02000001u, 0x80080000u,
        };
        memcpy(out + 89, words, sizeof(words));
    }
    memcpy(out + 91, game + 256, 55 * sizeof(DWORD));
}
static void make_early(const DWORD *game, DWORD *out)
{
    {
        static const DWORD words[] = {
            0xffff0300u,
        };
        memcpy(out + 0, words, sizeof(words));
    }
    memcpy(out + 1, game + 158, 6 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x05000051u, 0xa00f0007u, 0x3a4ccccdu, 0x3aa3d70au, 0x394ccccdu, 0x39a3d70au,
            0x0200001fu, 0x80000000u, 0x90031000u, 0x0200001fu, 0x80000005u, 0x900f0000u,
            0x0200001fu, 0x80040005u, 0x90070002u,
        };
        memcpy(out + 7, words, sizeof(words));
    }
    memcpy(out + 22, game + 176, 5 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0xa00f0802u, 0x04000004u, 0x80030000u, 0x90e41000u, 0xa0e40007u, 0xa0ee0007u,
        };
        memcpy(out + 27, words, sizeof(words));
    }
    memcpy(out + 33, game + 240, 3 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0xa0e40802u, 0x03000005u, 0x80080000u, 0x80000003u, 0x90aa0000u, 0x02000001u,
            0x80020001u, 0xa0aa0006u, 0x02010029u, 0x80ff0000u, 0xa0aa0006u, 0x02000001u,
            0x80030004u, 0x80e40000u, 0x02000001u, 0x800c0004u, 0xa0aa0006u, 0x0300005fu,
            0x802f0002u, 0x80e40004u,
        };
        memcpy(out + 36, words, sizeof(words));
    }
    memcpy(out + 56, game + 276, 15 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x91ff0000u,
        };
        memcpy(out + 71, words, sizeof(words));
    }
    memcpy(out + 72, game + 292, 6 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x80320001u, 0x80000000u, 0x80ff0000u, 0x0000002bu, 0x02000001u, 0x80080800u,
            0x80550001u, 0x02000001u, 0x80070800u, 0x90e40002u, 0x0000ffffu,
        };
        memcpy(out + 78, words, sizeof(words));
    }
}
static void make_billboard(const DWORD *game, DWORD *out)
{
    {
        static const DWORD words[] = {
            0xfffe0300u,
        };
        memcpy(out + 0, words, sizeof(words));
    }
    memcpy(out + 1, game + 227, 40 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x80000005u, 0xe00f0001u,
        };
        memcpy(out + 41, words, sizeof(words));
    }
    memcpy(out + 43, game + 275, 4 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x80000000u, 0xe00f0006u,
        };
        memcpy(out + 47, words, sizeof(words));
    }
    memcpy(out + 49, game + 306, 19 * sizeof(DWORD));
    memcpy(out + 68, game + 395, 17 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x800f0002u,
        };
        memcpy(out + 85, words, sizeof(words));
    }
    memcpy(out + 86, game + 413, 3 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x800f0002u, 0x81000004u, 0xa0e40012u, 0x80e40002u, 0x03000005u, 0x800f0007u,
            0x80000004u, 0xa0e40011u, 0x04000004u, 0x800f0000u, 0x80550004u, 0xa0e40012u,
            0x80e40007u,
        };
        memcpy(out + 89, words, sizeof(words));
    }
    memcpy(out + 102, game + 519, 13 * sizeof(DWORD));
    memcpy(out + 115, game + 556, 5 * sizeof(DWORD));
    memcpy(out + 120, game + 651, 120 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x80070002u,
        };
        memcpy(out + 240, words, sizeof(words));
    }
    memcpy(out + 241, game + 772, 3 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x04000004u, 0xe0070003u, 0x90e40005u, 0x80ff0001u, 0x80e40002u, 0x02000001u,
            0xe0030001u, 0x90e40004u, 0x02000001u, 0xe0040001u, 0x90ff0005u,
        };
        memcpy(out + 244, words, sizeof(words));
    }
    memcpy(out + 255, game + 787, 20 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0xe0080001u, 0x80ff0000u,
        };
        memcpy(out + 275, words, sizeof(words));
    }
    memcpy(out + 277, game + 809, 3 * sizeof(DWORD));
    {
        static const DWORD words[] = {
            0x0000ffffu,
        };
        memcpy(out + 280, words, sizeof(words));
    }
}
