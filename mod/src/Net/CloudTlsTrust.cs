using System;
using System.Net.Security;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;

namespace SpireAdvisor.Net;

/// <summary>Trust the known personal cloud's public key without a system certificate install.
/// Other endpoints retain ordinary platform certificate validation.</summary>
internal static class CloudTlsTrust
{
    // Public SPKI hash only. No credential or private key is embedded.
    private static readonly byte[] PersonalCloudKey = Convert.FromHexString(
        "8986a0873c66d3fd83e66d97a67a859b6643a0e29ad25cd1d1ce1e29d5c5c289");

    internal static bool Validate(string host, X509Certificate? certificate, SslPolicyErrors errors)
    {
        if (host != "150.40.181.232" && host != "10.0.111.2")
            return errors == SslPolicyErrors.None;
        // Pinning does not disable endpoint identity or expiry verification.
        if (certificate == null ||
            (errors & ~SslPolicyErrors.RemoteCertificateChainErrors) != SslPolicyErrors.None)
            return false;
        using var leaf = new X509Certificate2(certificate);
        DateTime now = DateTime.UtcNow;
        if (now < leaf.NotBefore.ToUniversalTime() || now > leaf.NotAfter.ToUniversalTime())
            return false;
        try
        {
            using RSA? rsa = leaf.GetRSAPublicKey();
            return rsa != null && CryptographicOperations.FixedTimeEquals(
                SHA256.HashData(rsa.ExportSubjectPublicKeyInfo()), PersonalCloudKey);
        }
        catch (CryptographicException) { return false; }
    }
}
