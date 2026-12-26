from django.core.mail.backends.smtp import EmailBackend
import smtplib

class UTF8EmailBackend(EmailBackend):
    """Custom email backend that handles UTF-8 passwords"""

    def _get_connection(self):
        """Override to handle UTF-8 passwords"""
        if self.connection:
            return self.connection
        try:
            self.connection = smtplib.SMTP(self.host, self.port)
            self.connection.ehlo()
            if self.use_tls:
                self.connection.starttls()
                self.connection.ehlo()
            if self.username and self.password:
                # Try login with configured password first.
                try:
                    self.connection.login(self.username, self.password)
                except UnicodeEncodeError:
                    # If encoding fails, try with latin-1 compatibility.
                    self.connection.login(
                        self.username.encode('utf-8').decode('latin-1'),
                        self.password.encode('utf-8').decode('latin-1'),
                    )
                except smtplib.SMTPAuthenticationError:
                    # Gmail app passwords are often copied with spaces.
                    compact_password = (self.password or '').replace(' ', '')
                    if compact_password and compact_password != self.password:
                        self.connection.login(self.username, compact_password)
                    else:
                        raise
            return self.connection
        except Exception as e:
            if self.connection:
                try:
                    self.connection.close()
                except:
                    pass
            self.connection = None
            raise
