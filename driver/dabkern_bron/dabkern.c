/*
 * dabkern - snelle bouwstenen voor de DAB+-ontvanger van EasyDX
 *
 *  - Viterbi-decoder voor de DAB-convolutiecode (K=7, rate 1/4, G = 133 171 145 133 octaal)
 *  - Reed-Solomon RS(120,110) voor DAB+-superframes (Phil Karn, LGPL)
 *  - AAC-decoder (faad2, GPL) met 960-frames voor DAB+
 *
 * Softbits: -127..127, positief = bit 1, 0 = onbekend (weggepunctureerd).
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "fec.h"
#include "neaacdec.h"

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

EXPORT int dk_versie(void) { return 1; }

/* ---------------- Viterbi ---------------- */
static const int G[4] = {0133, 0171, 0145, 0133};
static uint8_t verwacht[128][4];      /* uitgangsbits per registerinhoud (7 bits) */
static int vit_klaar = 0;

static int pariteit(int x) { x ^= x >> 4; x ^= x >> 2; x ^= x >> 1; return x & 1; }

static void vit_init(void)
{
    for (int r = 0; r < 128; r++)
        for (int j = 0; j < 4; j++)
            verwacht[r][j] = (uint8_t)pariteit(r & G[j]);
    vit_klaar = 1;
}

/* soft: 4*(nbits+6) waarden; out: nbits bytes (0/1). Geeft de eindmetriek terug
   (lager = betere ontvangst; handig als kwaliteitsmaat). */
EXPORT float dk_viterbi(const float *soft, int nbits, uint8_t *out)
{
    if (!vit_klaar) vit_init();
    int n = nbits + 6;
    float m[64], nm[64];
    uint8_t *beslis = (uint8_t *)malloc((size_t)n * 64);
    if (!beslis) return -1.0f;
    for (int s = 0; s < 64; s++) m[s] = (s == 0) ? 0.0f : 1e9f;
    for (int t = 0; t < n; t++) {
        const float *y = soft + 4 * t;
        for (int ns = 0; ns < 64; ns++) {
            int b = ns >> 5;
            float beste = 3e9f; int kies = 0;
            for (int x = 0; x < 2; x++) {
                int s = ((ns << 1) & 63) | x;
                int r = (b << 6) | s;
                float kost = m[s];
                for (int j = 0; j < 4; j++)
                    kost += verwacht[r][j] ? -y[j] : y[j];
                if (kost < beste) { beste = kost; kies = x; }
            }
            nm[ns] = beste;
            beslis[(size_t)t * 64 + ns] = (uint8_t)kies;
        }
        float mn = nm[0];
        for (int s = 1; s < 64; s++) if (nm[s] < mn) mn = nm[s];
        for (int s = 0; s < 64; s++) m[s] = nm[s] - mn;
    }
    /* terugzoeken vanaf toestand 0 (staartbits zijn nullen) */
    int st = 0;
    for (int t = n - 1; t >= 0; t--) {
        int b = st >> 5;
        if (t < nbits) out[t] = (uint8_t)b;
        int x = beslis[(size_t)t * 64 + st];
        st = ((st << 1) & 63) | x;
    }
    free(beslis);
    return m[0];
}

/* ---------------- Reed-Solomon (superframe) ---------------- */
static void *rs = NULL;

static void rs_init(void) { if (!rs) rs = init_rs_char(8, 0x11D, 0, 1, 10, 135); }

/* Corrigeert een DAB+-superframe ter plekke. Geeft aantal correcties, of -1 bij onherstelbare fouten. */
EXPORT int dk_rs_superframe(uint8_t *sf, int sf_len)
{
    rs_init();
    int sub = sf_len / 120, totaal = 0, fout = 0;
    uint8_t pak[120];
    int pos[10];
    for (int i = 0; i < sub; i++) {
        for (int p = 0; p < 120; p++) pak[p] = sf[p * sub + i];
        int c = decode_rs_char(rs, pak, pos, 0);
        if (c < 0) { fout = 1; continue; }
        totaal += c;
        for (int p = 0; p < 110; p++) sf[p * sub + i] = pak[p];
    }
    return fout ? -1 : totaal;
}

/* Voor tests: maakt de RS-pariteit van een superframe (data in de eerste 110*sub bytes). */
EXPORT void dk_rs_codeer(uint8_t *sf, int sf_len)
{
    rs_init();
    int sub = sf_len / 120;
    uint8_t pak[110], par[10];
    for (int i = 0; i < sub; i++) {
        for (int p = 0; p < 110; p++) pak[p] = sf[p * sub + i];
        encode_rs_char(rs, pak, par);
        for (int p = 0; p < 10; p++) sf[(110 + p) * sub + i] = par[p];
    }
}

/* ---------------- AAC (faad2) ---------------- */
EXPORT void *dk_aac_open(const uint8_t *asc, int len, int *samplerate, int *kanalen)
{
    NeAACDecHandle h = NeAACDecOpen();
    if (!h) return NULL;
    NeAACDecConfigurationPtr c = NeAACDecGetCurrentConfiguration(h);
    c->outputFormat = FAAD_FMT_16BIT;
    c->dontUpSampleImplicitSBR = 0;
    c->downMatrix = 0;
    NeAACDecSetConfiguration(h, c);
    unsigned long sr = 0; unsigned char ch = 0;
    if (NeAACDecInit2(h, (unsigned char *)asc, (unsigned long)len, &sr, &ch) != 0) {
        NeAACDecClose(h);
        return NULL;
    }
    *samplerate = (int)sr;
    *kanalen = (int)ch;
    return h;
}

/* Geeft aantal 16-bit samples (alle kanalen samen) terug; -fout bij een fout; kanalen/samplerate van dit frame. */
EXPORT int dk_aac_decode(void *h, const uint8_t *au, int len, int16_t *uit, int max, int *kanalen, int *samplerate)
{
    NeAACDecFrameInfo info;
    void *p = NeAACDecDecode((NeAACDecHandle)h, &info, (unsigned char *)au, (unsigned long)len);
    if (info.error) return -(int)info.error;
    if (!p || info.samples == 0) return 0;
    int n = (int)info.samples;
    if (n > max) n = max;
    memcpy(uit, p, (size_t)n * 2);
    *kanalen = info.channels;
    *samplerate = (int)info.samplerate;
    return n;
}

EXPORT void dk_aac_close(void *h) { if (h) NeAACDecClose((NeAACDecHandle)h); }
